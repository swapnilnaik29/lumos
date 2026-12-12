"""Bounded drop-oldest camera frame ingestion queue and rolling performance telemetry.

Backpressure & real-time guarantees:
- Thread-safe bounded deque (`camera_frame_queue_size`, default 4) so burst traffic
  never grows memory unbounded and never blocks HTTP, TCP, or UDP frame ingestion.
- Drop-oldest / keep-newest semantics on overload: when full, the oldest frame is
  evicted immediately and tracked in `frames_dropped_overload`.
- `pop_latest()` lets the vision worker jump directly to the newest frame with zero
  stale latency buildup (discarding superseded queued frames cleanly).
- Protects against out-of-order frames, 32-bit sequence rollover, and camera reconnects.
- Computes rolling-window FPS (never poisoned by past disconnects or stale timestamps).
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone

from app.core.config import get_settings

logger = logging.getLogger("lumos.camera.ingestion")

FPS_WINDOW_SECONDS = 3.0
RECONNECT_SEQ_RESET_SECONDS = 2.0
OVERLOAD_INDICATOR_WINDOW_SECONDS = 3.0
DEFAULT_FRAME_QUEUE_CAPACITY = 4


@dataclass
class FramePacket:
    device_id: str
    sequence: int
    client_timestamp: float
    received_at: datetime
    received_monotonic: float
    jpeg_bytes: bytes
    receive_ms: float = 0.0
    queue_insert_ms: float = 0.0


def _is_valid_jpeg_bytes(data: bytes) -> bool:
    """Fast structural JPEG validation (SOI + minimum length + EOI/SOF)."""
    if len(data) < 12 or data[:2] != b"\xff\xd8":
        return False
    return b"\xff\xd9" in data[-64:] or b"\xff\xc0" in data or b"\xff\xc2" in data


def is_newer_sequence(seq: int, prev_seq: int) -> bool:
    """Return True if seq is newer than prev_seq (handles uint32 rollover & camera reboot)."""
    if seq == prev_seq:
        return False
    # Camera rebooted back to small sequence number
    if seq <= 10 and prev_seq > 50:
        return True
    diff = (seq - prev_seq) & 0xFFFFFFFF
    return 0 < diff < 0x80000000


class CameraIngestionService:
    """Thread-safe bounded drop-oldest frame queue and rolling camera/vision telemetry."""

    def __init__(self, max_queue_size: int | None = None) -> None:
        self._cond = threading.Condition()
        if max_queue_size is None:
            settings = get_settings()
            configured = getattr(settings, "camera_frame_queue_size", DEFAULT_FRAME_QUEUE_CAPACITY)
            self._queue_capacity: int = max(1, int(configured))
        else:
            self._queue_capacity = max(1, int(max_queue_size))

        self._queue: deque[FramePacket] = deque()
        self._latest_jpeg: bytes | None = None
        self._frame_version: int = 0
        self._active_device_id: str | None = None

        self._total_received: int = 0
        self._total_dropped: int = 0
        self._total_processed: int = 0
        self._frames_queued: int = 0
        self._frames_dropped_overload: int = 0
        self._frames_dropped_stale_seq: int = 0
        self._frames_dropped_superseded: int = 0
        self._peak_queue_depth: int = 0
        self._last_overload_mono: float | None = None

        self._last_seq_by_device: dict[str, int] = {}
        self._last_received_by_device: dict[str, float] = {}
        self._last_received_monotonic: float | None = None

        self._recent_recv_ts: deque[float] = deque(maxlen=300)
        self._recent_proc_ts: deque[float] = deque(maxlen=300)

        self._receive_ms: deque[float] = deque(maxlen=60)
        self._queue_insert_ms: deque[float] = deque(maxlen=60)
        self._frame_age_ms: deque[float] = deque(maxlen=60)
        self._max_frame_age_ms: float = 0.0

        self._decode_ms: deque[float] = deque(maxlen=60)
        self._resize_ms: deque[float] = deque(maxlen=60)
        self._color_ms: deque[float] = deque(maxlen=60)
        self._pose_ms: deque[float] = deque(maxlen=60)
        self._hands_ms: deque[float] = deque(maxlen=60)
        self._db_ms: deque[float] = deque(maxlen=60)
        self._ws_ms: deque[float] = deque(maxlen=60)
        self._inference_ms: deque[float] = deque(maxlen=60)
        self._total_latency_ms: deque[float] = deque(maxlen=60)

        # UDP receiver stats snapshot updated by UdpFrameReceiver
        self._udp_stats: dict = {
            "udp_packets_received": 0,
            "udp_packet_rate": 0.0,
            "udp_incomplete_frames": 0,
            "udp_missing_chunks_est": 0,
            "udp_sequence_gaps": 0,
        }
        # TCP stream server stats snapshot updated by CameraStreamServer
        self._stream_stats: dict = {
            "tcp_stream_running": False,
            "tcp_stream_port": 8002,
            "tcp_active_clients": 0,
            "tcp_frames_received": 0,
            "tcp_bind_error": None,
        }
        # Vision detector backend & sync backpressure status updated by VisionPipeline
        self._vision_stats: dict = {
            "vision_backend": "initializing",
            "detectors_active": False,
            "pose_model_loaded": False,
            "hand_model_loaded": False,
            "vision_sync_dropped": 0,
        }
        self._last_perf_log_mono: float = 0.0

    @property
    def queue_capacity(self) -> int:
        with self._cond:
            return self._queue_capacity

    def configure_queue_capacity(self, capacity: int) -> None:
        """Update bounded queue capacity safely, dropping oldest excess frames if shrunk."""
        new_cap = max(1, int(capacity))
        with self._cond:
            self._queue_capacity = new_cap
            while len(self._queue) > self._queue_capacity:
                self._queue.popleft()
                self._total_dropped += 1
                self._frames_dropped_overload += 1

    def update_udp_stats(self, udp_stats: dict) -> None:
        with self._cond:
            self._udp_stats.update(udp_stats)

    def update_stream_server_stats(self, stream_stats: dict) -> None:
        with self._cond:
            self._stream_stats.update(stream_stats)

    def update_vision_status(self, vision_stats: dict) -> None:
        with self._cond:
            self._vision_stats.update(vision_stats)

    def reset_device_sequence(self, device_id: str) -> None:
        """Reset tracked sequence for a device (e.g. on fresh TCP reconnect)."""
        with self._cond:
            self._last_seq_by_device.pop(device_id, None)
            self._last_received_by_device.pop(device_id, None)

    def ingest_jpeg(
        self,
        jpeg_bytes: bytes,
        device_id: str,
        sequence: int,
        client_timestamp: float,
        receive_ms: float = 0.0,
    ) -> tuple[bool, bool]:
        """Validate JPEG and enqueue into bounded drop-oldest queue (non-blocking)."""
        if not _is_valid_jpeg_bytes(jpeg_bytes):
            logger.warning("Rejected invalid JPEG frame seq=%s from device=%s", sequence, device_id)
            return False, False

        now_utc = datetime.now(timezone.utc)
        now_mono = time.monotonic()

        t_q0 = time.perf_counter()
        dropped_previous = False
        stale_seq = False

        with self._cond:
            prev_seq = self._last_seq_by_device.get(device_id)
            prev_mono = self._last_received_by_device.get(device_id)
            timed_out_reconnect = (
                prev_mono is not None and (now_mono - prev_mono) >= RECONNECT_SEQ_RESET_SECONDS
            )

            if (
                prev_seq is not None
                and sequence > 0
                and not timed_out_reconnect
                and not is_newer_sequence(sequence, prev_seq)
            ):
                stale_seq = True
                self._total_dropped += 1
                self._frames_dropped_stale_seq += 1
            else:
                if sequence > 0:
                    self._last_seq_by_device[device_id] = sequence
                self._last_received_by_device[device_id] = now_mono

                # Drop-oldest backpressure when bounded queue is at capacity
                while len(self._queue) >= self._queue_capacity:
                    self._queue.popleft()
                    self._total_dropped += 1
                    self._frames_dropped_overload += 1
                    self._last_overload_mono = now_mono
                    dropped_previous = True

                q_ms = (time.perf_counter() - t_q0) * 1000.0
                pkt = FramePacket(
                    device_id=device_id,
                    sequence=sequence,
                    client_timestamp=client_timestamp,
                    received_at=now_utc,
                    received_monotonic=now_mono,
                    jpeg_bytes=jpeg_bytes,
                    receive_ms=receive_ms,
                    queue_insert_ms=q_ms,
                )
                self._queue.append(pkt)
                self._frames_queued += 1
                depth = len(self._queue)
                if depth > self._peak_queue_depth:
                    self._peak_queue_depth = depth

                self._latest_jpeg = jpeg_bytes
                self._frame_version += 1
                self._active_device_id = device_id
                self._total_received += 1
                self._last_received_monotonic = now_mono
                self._recent_recv_ts.append(now_mono)
                self._receive_ms.append(receive_ms)
                self._queue_insert_ms.append(q_ms)
                self._cond.notify_all()

        if stale_seq:
            return True, True

        return True, dropped_previous

    def pop_next(self, timeout: float = 0.2, latest_only: bool = False) -> FramePacket | None:
        """Wait for a queued frame.

        - `latest_only=False`: pops the oldest buffered frame (FIFO within bounded queue).
        - `latest_only=True`: jumps directly to the newest frame and discards stale older frames.
        """
        deadline = time.monotonic() + timeout
        with self._cond:
            while not self._queue:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=remaining)

            if latest_only:
                pkt = self._queue.pop()
                skipped = len(self._queue)
                if skipped > 0:
                    self._queue.clear()
                    self._frames_dropped_superseded += skipped
                    self._total_dropped += skipped
                return pkt

            return self._queue.popleft()

    def pop_latest(self, timeout: float = 0.2) -> FramePacket | None:
        """Pop the newest available frame immediately, dropping any stale older queued frames."""
        return self.pop_next(timeout=timeout, latest_only=True)

    def notify_shutdown(self) -> None:
        with self._cond:
            self._cond.notify_all()

    def record_processing_metrics(
        self,
        frame_age_ms: float,
        decode_ms: float,
        resize_ms: float,
        color_ms: float,
        pose_ms: float,
        hands_ms: float,
        db_ms: float,
        ws_ms: float,
        inference_ms: float,
        total_ms: float,
    ) -> None:
        """Record rolling worker performance metrics and log every 3 seconds."""
        now_mono = time.monotonic()
        should_log = False
        with self._cond:
            self._total_processed += 1
            self._recent_proc_ts.append(now_mono)
            self._frame_age_ms.append(frame_age_ms)
            if frame_age_ms > self._max_frame_age_ms:
                self._max_frame_age_ms = frame_age_ms
            self._decode_ms.append(decode_ms)
            self._resize_ms.append(resize_ms)
            self._color_ms.append(color_ms)
            self._pose_ms.append(pose_ms)
            self._hands_ms.append(hands_ms)
            self._db_ms.append(db_ms)
            self._ws_ms.append(ws_ms)
            self._inference_ms.append(inference_ms)
            self._total_latency_ms.append(total_ms)
            if (now_mono - self._last_perf_log_mono) >= 3.0:
                self._last_perf_log_mono = now_mono
                should_log = True

        if should_log:
            s = self.get_stats()
            logger.info(
                "[PERF] RecvFPS: %.1f | InferFPS: %.1f | Q: %d/%d | DropOverload: %d | "
                "AgeAvg/Max: %.1f/%.1fms | Dec: %.1fms | Pose: %.1fms | Hands: %.1fms | "
                "Total: %.1fms | Backend: %s",
                s["received_fps"],
                s["processed_fps"],
                s["queue_depth"],
                s["queue_capacity"],
                s["frames_dropped_overload"],
                s["avg_frame_age_ms"],
                s["max_frame_age_ms"],
                s["avg_decode_ms"],
                s["avg_pose_ms"],
                s["avg_hands_ms"],
                s["avg_total_latency_ms"],
                s["vision_backend"],
            )

    def get_latest_jpeg(self) -> bytes | None:
        with self._cond:
            return self._latest_jpeg

    def get_latest_jpeg_with_version(self) -> tuple[bytes | None, int]:
        with self._cond:
            return self._latest_jpeg, self._frame_version

    def is_connected(self) -> bool:
        settings = get_settings()
        with self._cond:
            if self._last_received_monotonic is None:
                return False
            return (time.monotonic() - self._last_received_monotonic) <= settings.camera_stale_seconds

    @staticmethod
    def _calc_fps(
        ts_deque: deque[float],
        now_mono: float | None = None,
        stale_seconds: float | None = None,
    ) -> float:
        """Compute rolling-window FPS over the last FPS_WINDOW_SECONDS."""
        if len(ts_deque) < 2:
            return 0.0
        now = now_mono if now_mono is not None else time.monotonic()
        if stale_seconds is not None and (now - ts_deque[-1]) > stale_seconds:
            return 0.0

        cutoff = now - FPS_WINDOW_SECONDS
        while len(ts_deque) > 2 and ts_deque[0] < cutoff:
            ts_deque.popleft()

        recent = [t for t in ts_deque if t >= cutoff]
        if len(recent) < 2:
            return 0.0
        span = recent[-1] - recent[0]
        if span <= 1e-6:
            return 0.0
        return round((len(recent) - 1) / span, 2)

    @staticmethod
    def _avg(d: deque[float]) -> float:
        return round(sum(d) / len(d), 2) if d else 0.0

    def get_fps(self) -> float:
        settings = get_settings()
        now_mono = time.monotonic()
        with self._cond:
            return self._calc_fps(
                self._recent_recv_ts,
                now_mono=now_mono,
                stale_seconds=float(settings.camera_stale_seconds),
            )

    def get_stats(self) -> dict:
        settings = get_settings()
        now_mono = time.monotonic()
        stale_sec = float(settings.camera_stale_seconds)
        with self._cond:
            connected = (
                self._last_received_monotonic is not None
                and (now_mono - self._last_received_monotonic) <= stale_sec
            )
            last_age_sec = (
                round(max(0.0, now_mono - self._last_received_monotonic), 2)
                if self._last_received_monotonic is not None
                else None
            )
            recv_fps = self._calc_fps(self._recent_recv_ts, now_mono=now_mono, stale_seconds=stale_sec)
            proc_fps = self._calc_fps(self._recent_proc_ts, now_mono=now_mono, stale_seconds=stale_sec)
            total = self._total_received + self._total_dropped
            drop_pct = round((self._total_dropped / total) * 100.0, 1) if total > 0 else 0.0
            q_depth = len(self._queue)
            overload_active = (
                q_depth >= self._queue_capacity
                or (
                    self._last_overload_mono is not None
                    and (now_mono - self._last_overload_mono) <= OVERLOAD_INDICATOR_WINDOW_SECONDS
                )
            )
            return {
                "connected": connected,
                "active_device_id": self._active_device_id,
                "frame_version": self._frame_version,
                "last_frame_age_seconds": last_age_sec,
                "fps": recv_fps,
                "received_fps": recv_fps,
                "processed_fps": proc_fps,
                "total_received": self._total_received,
                "total_processed": self._total_processed,
                "total_dropped": self._total_dropped,
                "drop_rate_percent": drop_pct,
                "pending_queue_size": q_depth,
                "queue_depth": q_depth,
                "queue_capacity": self._queue_capacity,
                "peak_queue_depth": self._peak_queue_depth,
                "frames_queued": self._frames_queued,
                "frames_dropped_overload": self._frames_dropped_overload,
                "frames_dropped_stale_seq": self._frames_dropped_stale_seq,
                "frames_dropped_superseded": self._frames_dropped_superseded,
                "overload_active": overload_active,
                "avg_receive_ms": self._avg(self._receive_ms),
                "avg_queue_insert_ms": self._avg(self._queue_insert_ms),
                "avg_frame_age_ms": self._avg(self._frame_age_ms),
                "max_frame_age_ms": round(self._max_frame_age_ms, 2),
                "avg_decode_ms": self._avg(self._decode_ms),
                "avg_resize_ms": self._avg(self._resize_ms),
                "avg_color_ms": self._avg(self._color_ms),
                "avg_pose_ms": self._avg(self._pose_ms),
                "avg_hands_ms": self._avg(self._hands_ms),
                "avg_db_ms": self._avg(self._db_ms),
                "avg_ws_ms": self._avg(self._ws_ms),
                "avg_inference_ms": self._avg(self._inference_ms),
                "avg_total_latency_ms": self._avg(self._total_latency_ms),
                **self._udp_stats,
                **self._stream_stats,
                **self._vision_stats,
            }


camera_ingestion = CameraIngestionService()
