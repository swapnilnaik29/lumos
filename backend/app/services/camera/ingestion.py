"""Hardware-independent camera frame ingestion service.

Processes incoming frames strictly in a bounded FIFO queue so frames are
handled in arrival order without unbounded memory growth.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone

import cv2
import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class FramePacket:
    device_id: str
    sequence: int
    client_timestamp: float
    received_at: datetime
    received_monotonic: float
    frame_bgr: np.ndarray


class CameraIngestionService:
    """Thread-safe bounded FIFO frame queue and camera metrics."""

    def __init__(self, max_queue_size: int | None = None) -> None:
        settings = get_settings()
        self._max_size = max(1, max_queue_size or settings.camera_queue_max_size)
        self._lock = threading.Lock()
        self._queue: deque[FramePacket] = deque()
        self._has_frames = threading.Event()
        self._total_received: int = 0
        self._total_dropped: int = 0
        self._last_received_monotonic: float | None = None
        self._recent_timestamps: deque[float] = deque(maxlen=30)

    def ingest_jpeg(
        self,
        jpeg_bytes: bytes,
        device_id: str,
        sequence: int,
        client_timestamp: float,
    ) -> tuple[bool, bool]:
        """Decode JPEG bytes and enqueue strictly at the tail of the FIFO queue.

        Returns (accepted, dropped_oldest_due_to_full_queue).
        """
        arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            logger.warning("Failed to decode JPEG frame seq=%s from device=%s", sequence, device_id)
            return False, False

        now_utc = datetime.now(timezone.utc)
        now_mono = time.monotonic()

        packet = FramePacket(
            device_id=device_id,
            sequence=sequence,
            client_timestamp=client_timestamp,
            received_at=now_utc,
            received_monotonic=now_mono,
            frame_bgr=frame,
        )

        dropped_oldest = False
        with self._lock:
            if len(self._queue) >= self._max_size:
                self._queue.popleft()
                self._total_dropped += 1
                dropped_oldest = True
            self._queue.append(packet)
            self._total_received += 1
            self._last_received_monotonic = now_mono
            self._recent_timestamps.append(now_mono)
            self._has_frames.set()

        return True, dropped_oldest

    def pop_next(self, timeout: float = 0.2) -> FramePacket | None:
        """Wait briefly for a queued frame and pop strictly from the front (FIFO)."""
        if not self._has_frames.wait(timeout=timeout):
            return None
        with self._lock:
            if not self._queue:
                self._has_frames.clear()
                return None
            pkt = self._queue.popleft()
            if not self._queue:
                self._has_frames.clear()
            return pkt

    def pop_latest(self, timeout: float = 0.2) -> FramePacket | None:
        """Backward-compatible alias delegating to strict FIFO pop_next."""
        return self.pop_next(timeout=timeout)

    def queue_size(self) -> int:
        with self._lock:
            return len(self._queue)

    def is_connected(self) -> bool:
        settings = get_settings()
        with self._lock:
            if self._last_received_monotonic is None:
                return False
            return (time.monotonic() - self._last_received_monotonic) <= settings.camera_stale_seconds

    def get_fps(self) -> float:
        with self._lock:
            if len(self._recent_timestamps) < 2:
                return 0.0
            span = self._recent_timestamps[-1] - self._recent_timestamps[0]
            if span <= 0:
                return 0.0
            return round((len(self._recent_timestamps) - 1) / span, 2)

    def get_stats(self) -> dict:
        with self._lock:
            return {
                "connected": self.is_connected(),
                "fps": self.get_fps(),
                "queue_size": len(self._queue),
                "max_queue_size": self._max_size,
                "total_received": self._total_received,
                "total_dropped": self._total_dropped,
            }


camera_ingestion = CameraIngestionService()
