"""Temporary laptop webcam publisher for LUMOS.

Captures frames from the local webcam, resizes and JPEG-encodes them, and
posts them to POST /api/v1/camera/frame at ~10 FPS using a latest-frame slot.
In production, this script is replaced by ESP32-CAM firmware using the exact
same backend endpoint and payload contract.
"""

from __future__ import annotations

import logging
import queue
import signal
import sys
import threading
import time
from dataclasses import dataclass

import cv2
import requests

from camera_config import CameraPublisherConfig

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("lumos.laptop_camera")


@dataclass
class LatestJpegSlot:
    sequence: int
    timestamp: float
    jpeg_bytes: bytes


class LaptopCameraPublisher:
    """Captures webcam frames and uploads them strictly in a bounded FIFO queue."""

    def __init__(self, config: CameraPublisherConfig) -> None:
        self.config = config
        self._stop_event = threading.Event()
        self._queue: queue.Queue[LatestJpegSlot] = queue.Queue(maxsize=16)

    def _capture_loop(self) -> None:
        cap: cv2.VideoCapture | None = None
        sequence = 0
        interval = 1.0 / max(1.0, self.config.target_fps)
        fps_counter = 0
        fps_window_start = time.monotonic()

        while not self._stop_event.is_set():
            if cap is None or not cap.isOpened():
                logger.info("Opening webcam index=%d ...", self.config.camera_index)
                cap = cv2.VideoCapture(self.config.camera_index)
                if not cap.isOpened():
                    logger.warning("Webcam unavailable; retrying in 2s")
                    time.sleep(2.0)
                    continue
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.frame_width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.frame_height)
                logger.info(
                    "Webcam connected (%dx%d, target %.1f FPS)",
                    self.config.frame_width,
                    self.config.frame_height,
                    self.config.target_fps,
                )

            loop_start = time.monotonic()
            ok, frame = cap.read()
            if not ok or frame is None:
                logger.warning("Webcam frame read failed; reopening camera")
                cap.release()
                cap = None
                time.sleep(0.5)
                continue

            resized = cv2.resize(
                frame,
                (self.config.frame_width, self.config.frame_height),
                interpolation=cv2.INTER_AREA,
            )
            encoded_ok, buf = cv2.imencode(
                ".jpg",
                resized,
                [int(cv2.IMWRITE_JPEG_QUALITY), self.config.jpeg_quality],
            )
            if encoded_ok:
                sequence += 1
                pkt = LatestJpegSlot(
                    sequence=sequence,
                    timestamp=time.time(),
                    jpeg_bytes=buf.tobytes(),
                )
                if self._queue.full():
                    try:
                        self._queue.get_nowait()
                    except queue.Empty:
                        pass
                try:
                    self._queue.put_nowait(pkt)
                except queue.Full:
                    pass

                fps_counter += 1
                now = time.monotonic()
                if (now - fps_window_start) >= 5.0:
                    actual_fps = fps_counter / (now - fps_window_start)
                    logger.info("Capture FPS: %.2f (seq=%d)", actual_fps, sequence)
                    fps_counter = 0
                    fps_window_start = now

            elapsed = time.monotonic() - loop_start
            sleep_for = interval - elapsed
            if sleep_for > 0:
                time.sleep(sleep_for)

        if cap is not None:
            cap.release()

    def _upload_loop(self) -> None:
        session = requests.Session()
        endpoint = f"{self.config.backend_url}/api/v1/camera/frame"
        sent_count = 0
        window_start = time.monotonic()
        connected_logged = False

        while not self._stop_event.is_set():
            try:
                pkt = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue

            try:
                resp = session.post(
                    endpoint,
                    data={
                        "device_id": self.config.device_id,
                        "sequence": str(pkt.sequence),
                        "timestamp": f"{pkt.timestamp:.3f}",
                    },
                    files={"frame": ("frame.jpg", pkt.jpeg_bytes, "image/jpeg")},
                    timeout=self.config.request_timeout_seconds,
                )
                if resp.status_code == 200:
                    if not connected_logged:
                        logger.info("Connected to backend frame endpoint: %s", endpoint)
                        connected_logged = True
                    sent_count += 1
                    now = time.monotonic()
                    if (now - window_start) >= 5.0:
                        logger.info("Upload FPS: %.2f", sent_count / (now - window_start))
                        sent_count = 0
                        window_start = now
                else:
                    logger.warning("Backend returned HTTP %d: %s", resp.status_code, resp.text[:120])
            except requests.RequestException as exc:
                if connected_logged:
                    logger.warning("Backend disconnected (%s); reconnecting...", exc)
                    connected_logged = False
                else:
                    logger.debug("Waiting for backend (%s)...", exc)
                time.sleep(1.0)

    def run(self) -> None:
        cap_thread = threading.Thread(target=self._capture_loop, name="cam-capture", daemon=True)
        up_thread = threading.Thread(target=self._upload_loop, name="cam-upload", daemon=True)
        cap_thread.start()
        up_thread.start()
        try:
            while not self._stop_event.is_set():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            self._stop_event.set()
            cap_thread.join(timeout=2.0)
            up_thread.join(timeout=2.0)
            logger.info("Laptop camera publisher stopped")


def main() -> None:
    cfg = CameraPublisherConfig()
    publisher = LaptopCameraPublisher(cfg)

    def _sig_handler(_sig, _frame) -> None:
        publisher._stop_event.set()

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)
    publisher.run()


if __name__ == "__main__":
    main()
