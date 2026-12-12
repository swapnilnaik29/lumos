"""Latest-frame-priority camera ingestion buffer and rolling performance metrics.

NOT a FIFO queue:
- Maintains at most ONE pending complete, validated JPEG frame.
- Newly arriving complete frames atomically replace any older pending frame.
- Protects against out-of-order frames, 32-bit sequence rollover, and camera reconnects.
- Computes rolling-window FPS (never poisoned by past disconnects or stale timestamps).
- Never blocks reception on vision inference.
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
    """Thread-safe latest-frame-priority slot (capacity 1) and rolling telemetry."""

    def __init__(self, max_queue_size: int | None = None) -> None:
        self._cond = threading.Condition()
        self._latest_frame: FramePacket | None = None
        self._latest_jpeg: bytes | None = None
        self._frame_version: int = 0
        self._active_device_id: str | None = None

        self._total_received: int = 0
        self._total_dropped: int = 0
        self._total_processed: int = 0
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
        self._last_perf_log_mono: float = 0.0

    def update_udp_stats(self, udp_stats: dict) -> None:
        with self._cond:
            self._udp_stats.update(udp_stats)

    def update_stream_server_stats(self, stream_stats: dict) -> None:
        with self._cond:
            self._stream_stats.update(stream_stats)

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
        """Validate JPEG and replace any older pending frame (non-blocking)."""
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
            else:
                if sequence > 0:
                    self._last_seq_by_device[device_id] = sequence
                self._last_received_by_device[device_id] = now_mono

                if self._latest_frame is not None:
                    self._total_dropped += 1
                    dropped_previous = True

                q_ms = (time.perf_counter() - t_q0) * 1000.0
                self._latest_frame = FramePacket(
                    device_id=device_id,
                    sequence=sequence,
                    client_timestamp=client_timestamp,
                    received_at=now_utc,
                    received_monotonic=now_mono,
                    jpeg_bytes=jpeg_bytes,
                    receive_ms=receive_ms,
                    queue_insert_ms=q_ms,
                )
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

    def pop_next(self, timeout: float = 0.2) -> FramePacket | None:
        """Wait on condition variable for newest pending frame and pop atomically."""
        deadline = time.monotonic() + timeout
        with self._cond:
            while self._latest_frame is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._cond.wait(timeout=remaining)

            pkt = self._latest_frame
            self._latest_frame = None
            return pkt

    def pop_latest(self, timeout: float = 0.2) -> FramePacket | None:
        return self.pop_next(timeout=timeout)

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
                "[PERF] RecvFPS: %.1f | InferFPS: %.1f | Replaced: %d | AgeAvg/Max: %.1f/%.1fms | "
                "Dec: %.1fms | Pose: %.1fms | Hands: %.1fms | Total: %.1fms | UDP_Incomp: %d",
                s["received_fps"],
                s["processed_fps"],
                s["total_dropped"],
                s["avg_frame_age_ms"],
                s["max_frame_age_ms"],
                s["avg_decode_ms"],
                s["avg_pose_ms"],
                s["avg_hands_ms"],
                s["avg_total_latency_ms"],
                s["udp_incomplete_frames"],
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
        """Compute rolling-window FPS over the last FPS_WINDOW_SECONDS.

        Prevents stale timestamps from past disconnects from dragging FPS down
        to 1-2 FPS on reconnect, and drops cleanly to 0.0 when camera is stale.
        """
        if len(ts_deque) < 2:
            return 0.0
        now = now_mono if now_mono is not None else time.monotonic()
        if stale_seconds is not None and (now - ts_deque[-1]) > stale_seconds:
            return 0.0

        cutoff = now - FPS_WINDOW_SECONDS
        # Prune expired timestamps from the left in O(k)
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
                "pending_queue_size": 1 if self._latest_frame is not None else 0,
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
            }


camera_ingestion = CameraIngestionService()
