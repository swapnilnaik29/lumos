"""High-FPS laptop webcam publisher for LUMOS.

Captures frames at smooth real-time FPS (with MJPG + single-frame buffer + DSHOW on Windows)
and streams the latest JPEG frame using:
- Primary (auto/tcp): Persistent raw TCP stream on port 8002 ([4-byte big-endian len][JPEG])
- Fallback/HTTP (auto/http): Keep-alive raw image/jpeg HTTP POST with TCP_NODELAY to port 8000
"""

from __future__ import annotations

import logging
import signal
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass

import cv2
import requests
from requests.adapters import HTTPAdapter

from camera_config import CameraPublisherConfig

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("lumos.laptop_camera")

MAX_RECONNECT_BACKOFF_SECONDS = 5.0
TCP_RETRY_INTERVAL_SECONDS = 15.0


class _TCPNoDelayHTTPAdapter(HTTPAdapter):
    """HTTPAdapter with TCP_NODELAY enabled to eliminate 40-200ms Nagle/Delayed-ACK stalls."""

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        socket_opts = list(pool_kwargs.get("socket_options") or [])
        socket_opts.append((socket.IPPROTO_TCP, socket.TCP_NODELAY, 1))
        pool_kwargs["socket_options"] = socket_opts
        return super().init_poolmanager(connections, maxsize, block=block, **pool_kwargs)


def _create_http_session() -> requests.Session:
    session = requests.Session()
    adapter = _TCPNoDelayHTTPAdapter(pool_connections=2, pool_maxsize=4)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


@dataclass
class LatestJpegSlot:
    sequence: int
    timestamp: float
    jpeg_bytes: bytes


class LaptopCameraPublisher:
    """Captures webcam frames cleanly and streams the latest frame with automatic reconnect."""

    def __init__(self, config: CameraPublisherConfig) -> None:
        self.config = config
        self._stop_event = threading.Event()
        self._slot_lock = threading.Lock()
        self._slot_event = threading.Event()
        self._latest: LatestJpegSlot | None = None

    def stop(self) -> None:
        self._stop_event.set()
        self._slot_event.set()

    def _open_webcam(self) -> cv2.VideoCapture | None:
        idx = self.config.camera_index
        cap: cv2.VideoCapture | None = None
        if sys.platform == "win32":
            cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap.release()
                cap = None
        if cap is None:
            cap = cv2.VideoCapture(idx)
        if not cap.isOpened():
            cap.release()
            return None

        # Prefer MJPG + minimal internal capture buffer for smooth low-latency 20-30 FPS
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        try:
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        except Exception:
            pass
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.frame_width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.frame_height)
        if self.config.target_fps > 0:
            cap.set(cv2.CAP_PROP_FPS, max(15.0, self.config.target_fps))
        return cap

    def _capture_loop(self) -> None:
        cap: cv2.VideoCapture | None = None
        sequence = 0
        fps_counter = 0
        fps_window_start = time.monotonic()
        open_backoff = 0.5
        consecutive_read_failures = 0
        min_frame_interval = (
            (1.0 / self.config.target_fps) if self.config.target_fps > 0 else 0.0
        )
        next_frame_mono = time.monotonic()

        while not self._stop_event.is_set():
            if cap is None or not cap.isOpened():
                logger.info("Opening webcam index=%d ...", self.config.camera_index)
                cap = self._open_webcam()
                if cap is None:
                    logger.warning("Webcam unavailable; retrying in %.1fs", open_backoff)
                    self._stop_event.wait(timeout=open_backoff)
                    open_backoff = min(MAX_RECONNECT_BACKOFF_SECONDS, open_backoff * 2.0)
                    continue
                open_backoff = 0.5
                consecutive_read_failures = 0
                actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                logger.info(
                    "Webcam connected (actual=%dx%d target=%dx%d target_fps=%.1f)",
                    actual_w,
                    actual_h,
                    self.config.frame_width,
                    self.config.frame_height,
                    self.config.target_fps,
                )

            ok, frame = cap.read()
            if not ok or frame is None:
                consecutive_read_failures += 1
                if consecutive_read_failures >= 5:
                    logger.warning("Webcam read failed repeatedly; reopening camera")
                    cap.release()
                    cap = None
                    consecutive_read_failures = 0
                    self._stop_event.wait(timeout=0.5)
                else:
                    self._stop_event.wait(timeout=0.05)
                continue
            consecutive_read_failures = 0

            h, w = frame.shape[:2]
            if w != self.config.frame_width or h != self.config.frame_height:
                frame = cv2.resize(
                    frame,
                    (self.config.frame_width, self.config.frame_height),
                    interpolation=cv2.INTER_LINEAR,
                )

            encoded_ok, buf = cv2.imencode(
                ".jpg",
                frame,
                [int(cv2.IMWRITE_JPEG_QUALITY), self.config.jpeg_quality],
            )
            if encoded_ok:
                sequence += 1
                pkt = LatestJpegSlot(
                    sequence=sequence,
                    timestamp=time.time(),
                    jpeg_bytes=buf.tobytes(),
                )
                with self._slot_lock:
                    self._latest = pkt
                    self._slot_event.set()

                fps_counter += 1
                now = time.monotonic()
                if (now - fps_window_start) >= 5.0:
                    actual_fps = fps_counter / (now - fps_window_start)
                    logger.info("Capture FPS: %.2f (seq=%d)", actual_fps, sequence)
                    fps_counter = 0
                    fps_window_start = now

            if min_frame_interval > 0.0:
                next_frame_mono += min_frame_interval
                sleep_sec = next_frame_mono - time.monotonic()
                if sleep_sec > 0.0:
                    self._stop_event.wait(timeout=sleep_sec)
                elif sleep_sec < -min_frame_interval * 2:
                    next_frame_mono = time.monotonic()

        if cap is not None:
            cap.release()

    def _connect_tcp(self) -> socket.socket | None:
        host = self.config.backend_host
        port = self.config.stream_port
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(self.config.request_timeout_seconds)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 131072)
            except OSError:
                pass
            sock.connect((host, port))
            return sock
        except OSError as exc:
            logger.debug("TCP stream connect failed to %s:%d (%s)", host, port, exc)
            try:
                sock.close()
            except OSError:
                pass
            return None

    @staticmethod
    def _close_socket(sock: socket.socket | None) -> None:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def _upload_loop(self) -> None:
        session = _create_http_session()
        endpoint = f"{self.config.backend_url}/api/v1/camera/frame"
        mode = self.config.transport if self.config.transport in ("auto", "tcp", "http") else "auto"

        tcp_sock: socket.socket | None = None
        last_tcp_attempt_mono = -TCP_RETRY_INTERVAL_SECONDS
        sent_count = 0
        window_start = time.monotonic()
        connected_transport: str | None = None
        backoff = 0.25

        try:
            while not self._stop_event.is_set():
                if not self._slot_event.wait(timeout=0.5):
                    continue
                if self._stop_event.is_set():
                    break

                with self._slot_lock:
                    pkt = self._latest
                    self._latest = None
                    self._slot_event.clear()

                if pkt is None:
                    continue

                now_mono = time.monotonic()
                sent_ok = False

                # 1. Try high-speed TCP stream on port 8002 (auto or tcp mode)
                if mode in ("auto", "tcp"):
                    if tcp_sock is None and (
                        mode == "tcp" or (now_mono - last_tcp_attempt_mono) >= TCP_RETRY_INTERVAL_SECONDS
                    ):
                        last_tcp_attempt_mono = now_mono
                        tcp_sock = self._connect_tcp()
                        if tcp_sock is not None:
                            logger.info(
                                "Connected to backend TCP stream %s:%d",
                                self.config.backend_host,
                                self.config.stream_port,
                            )
                            connected_transport = "tcp"
                            backoff = 0.25

                    if tcp_sock is not None:
                        try:
                            hdr = struct.pack("!I", len(pkt.jpeg_bytes))
                            tcp_sock.sendall(hdr + pkt.jpeg_bytes)
                            sent_ok = True
                        except OSError as exc:
                            logger.warning("TCP stream disconnected (%s); reconnecting...", exc)
                            self._close_socket(tcp_sock)
                            tcp_sock = None
                            connected_transport = None
                            if mode == "tcp":
                                self._stop_event.wait(timeout=backoff)
                                backoff = min(MAX_RECONNECT_BACKOFF_SECONDS, backoff * 2.0)
                                continue

                # 2. HTTP raw image/jpeg POST on port 8000 (http mode or auto fallback)
                if not sent_ok and mode in ("auto", "http"):
                    try:
                        resp = session.post(
                            endpoint,
                            data=pkt.jpeg_bytes,
                            headers={
                                "Content-Type": "image/jpeg",
                                "X-Device-Id": self.config.device_id,
                                "X-Sequence": str(pkt.sequence),
                                "X-Timestamp": f"{pkt.timestamp:.3f}",
                            },
                            timeout=self.config.request_timeout_seconds,
                        )
                        if resp.status_code == 200:
                            if connected_transport != "http":
                                logger.info("Connected to backend HTTP endpoint: %s", endpoint)
                                connected_transport = "http"
                            backoff = 0.25
                            sent_ok = True
                        else:
                            logger.warning(
                                "Backend returned HTTP %d: %s", resp.status_code, resp.text[:120]
                            )
                            self._stop_event.wait(timeout=backoff)
                            backoff = min(MAX_RECONNECT_BACKOFF_SECONDS, backoff * 2.0)
                    except requests.RequestException as exc:
                        if connected_transport is not None:
                            logger.warning("Backend HTTP disconnected (%s); reconnecting...", exc)
                            connected_transport = None
                        # Reset pooled sockets cleanly on error
                        try:
                            session.close()
                        except Exception:
                            pass
                        session = _create_http_session()
                        self._stop_event.wait(timeout=backoff)
                        backoff = min(MAX_RECONNECT_BACKOFF_SECONDS, backoff * 2.0)

                if sent_ok:
                    sent_count += 1
                    now = time.monotonic()
                    if (now - window_start) >= 5.0:
                        logger.info(
                            "Upload FPS (%s): %.2f",
                            connected_transport or mode,
                            sent_count / (now - window_start),
                        )
                        sent_count = 0
                        window_start = now
        finally:
            self._close_socket(tcp_sock)
            try:
                session.close()
            except Exception:
                pass

    def run(self) -> None:
        cap_thread = threading.Thread(target=self._capture_loop, name="cam-capture", daemon=True)
        up_thread = threading.Thread(target=self._upload_loop, name="cam-upload", daemon=True)
        cap_thread.start()
        up_thread.start()
        try:
            while not self._stop_event.is_set():
                time.sleep(0.25)
        except KeyboardInterrupt:
            pass
        finally:
            self.stop()
            cap_thread.join(timeout=2.0)
            up_thread.join(timeout=2.0)
            logger.info("Laptop camera publisher stopped")


def main() -> None:
    cfg = CameraPublisherConfig()
    publisher = LaptopCameraPublisher(cfg)

    def _sig_handler(_sig, _frame) -> None:
        publisher.stop()

    signal.signal(signal.SIGINT, _sig_handler)
    signal.signal(signal.SIGTERM, _sig_handler)
    publisher.run()


if __name__ == "__main__":
    main()
