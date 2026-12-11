"""Hardware-independent camera frame ingestion service.

Uses a latest-frame slot (capacity 1): if a new frame arrives before the
previous frame was picked up by vision processing, the stale frame is discarded
so the backend always processes only what it can keep up with.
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
    """Thread-safe latest-frame buffer and camera metrics."""

    def __init__(self, max_queue_size: int | None = None) -> None:
        self._lock = threading.Lock()
        self._latest_frame: FramePacket | None = None
        self._latest_jpeg: bytes | None = None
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
        """Decode JPEG bytes and store as the latest frame, dropping any stale unconsumed frame."""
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

        dropped_previous = False
        with self._lock:
            if self._latest_frame is not None:
                self._total_dropped += 1
                dropped_previous = True
            self._latest_frame = packet
            self._latest_jpeg = jpeg_bytes
            self._total_received += 1
            self._last_received_monotonic = now_mono
            self._recent_timestamps.append(now_mono)
            self._has_frames.set()

        return True, dropped_previous

    def pop_next(self, timeout: float = 0.2) -> FramePacket | None:
        """Wait briefly for a frame and pop the latest available frame."""
        if not self._has_frames.wait(timeout=timeout):
            return None
        with self._lock:
            pkt = self._latest_frame
            self._latest_frame = None
            self._has_frames.clear()
            return pkt

    def pop_latest(self, timeout: float = 0.2) -> FramePacket | None:
        return self.pop_next(timeout=timeout)

    def get_latest_jpeg(self) -> bytes | None:
        with self._lock:
            return self._latest_jpeg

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
                "total_received": self._total_received,
                "total_dropped": self._total_dropped,
            }


camera_ingestion = CameraIngestionService()
