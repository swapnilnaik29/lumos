"""Dedicated high-speed TCP JPEG stream server on port 8002.

Separates continuous camera frame ingestion from port 8000 (REST/WebSocket/Voice/MCP)
so camera traffic never overloads control/API traffic.

Wire protocol per frame (big-endian):
  [4 bytes: uint32 jpeg_length] + [jpeg_length bytes: raw JPEG]
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import struct
import time

from app.services.camera.ingestion import camera_ingestion

logger = logging.getLogger("lumos.camera.stream_server")

MAX_FRAME_BYTES = 512 * 1024  # 512 KB sanity cap
HEADER_READ_TIMEOUT_SECONDS = 10.0
BODY_READ_TIMEOUT_SECONDS = 5.0
CLIENT_RCVBUF_BYTES = 256 * 1024


class CameraStreamServer:
    """Asyncio TCP server receiving raw length-prefixed JPEG frames."""

    def __init__(self) -> None:
        self._server: asyncio.AbstractServer | None = None
        self._clients: set[asyncio.StreamWriter] = set()
        self._seq_by_device: dict[str, int] = {}
        self._total_frames: int = 0
        self._bind_error: str | None = None
        self.host: str = "0.0.0.0"
        self.port: int = 8002

    @property
    def is_running(self) -> bool:
        return self._server is not None and self._server.is_serving()

    @property
    def active_clients_count(self) -> int:
        return len(self._clients)

    def _publish_stats(self) -> None:
        camera_ingestion.update_stream_server_stats(
            {
                "tcp_stream_running": self.is_running,
                "tcp_stream_port": self.port,
                "tcp_active_clients": len(self._clients),
                "tcp_frames_received": self._total_frames,
                "tcp_bind_error": self._bind_error,
            }
        )

    async def start(self, host: str = "0.0.0.0", port: int = 8002) -> None:
        if self._server is not None:
            return
        self.host = host
        self.port = port
        self._bind_error = None
        try:
            server_kwargs: dict = {
                "host": self.host,
                "port": self.port,
                "limit": MAX_FRAME_BYTES + 64,
            }
            if os.name != "nt":
                server_kwargs["reuse_address"] = True
            self._server = await asyncio.start_server(self._handle_client, **server_kwargs)
            logger.info("CameraStreamServer listening on %s:%s", self.host, self.port)
        except OSError as exc:
            self._bind_error = str(exc)
            logger.warning("CameraStreamServer could not bind %s:%s (%s)", self.host, self.port, exc)
            self._server = None
        self._publish_stats()

    async def stop(self) -> None:
        # Close all active client sockets first so wait_closed() cannot hang in Python 3.12+
        clients = list(self._clients)
        self._clients.clear()
        for writer in clients:
            try:
                writer.close()
            except Exception:
                pass
        for writer in clients:
            try:
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except Exception:
                pass

        if self._server is not None:
            self._server.close()
            try:
                await asyncio.wait_for(self._server.wait_closed(), timeout=2.0)
            except asyncio.TimeoutError:
                logger.warning("CameraStreamServer wait_closed timed out")
            self._server = None
            logger.info("CameraStreamServer stopped")
        self._publish_stats()

    @staticmethod
    def _configure_client_socket(writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        if sock is None:
            return
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except OSError:
            pass
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, CLIENT_RCVBUF_BYTES)
        except OSError:
            pass

    @staticmethod
    def _device_id_for_peer(peer_ip: str) -> str:
        if peer_ip in ("127.0.0.1", "::1", "localhost"):
            return f"local-cam-{peer_ip}"
        return f"esp32-cam-{peer_ip}"

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername")
        peer_ip = peer[0] if isinstance(peer, tuple) and peer else "esp32"
        device_id = self._device_id_for_peer(peer_ip)
        self._configure_client_socket(writer)

        # Reset device sequence tracking on fresh TCP connection and keep a monotonic counter
        # so reconnecting cameras never lose frames 1..prev_seq as stale.
        camera_ingestion.reset_device_sequence(device_id)
        seq = self._seq_by_device.get(device_id, 0)
        conn_frames = 0

        self._clients.add(writer)
        self._publish_stats()
        logger.info("[CAM-STREAM] Connected: %s (device_id=%s)", peer, device_id)
        try:
            while True:
                t0 = time.perf_counter()
                hdr = await asyncio.wait_for(
                    reader.readexactly(4),
                    timeout=HEADER_READ_TIMEOUT_SECONDS,
                )
                (jpeg_len,) = struct.unpack("!I", hdr)
                if jpeg_len == 0 or jpeg_len > MAX_FRAME_BYTES:
                    logger.warning(
                        "[CAM-STREAM] Invalid frame size=%s from %s; closing", jpeg_len, peer
                    )
                    break
                jpeg_bytes = await asyncio.wait_for(
                    reader.readexactly(jpeg_len),
                    timeout=BODY_READ_TIMEOUT_SECONDS,
                )
                recv_ms = (time.perf_counter() - t0) * 1000.0
                seq = (seq + 1) & 0xFFFFFFFF
                if seq == 0:
                    seq = 1
                self._seq_by_device[device_id] = seq
                conn_frames += 1
                self._total_frames += 1

                camera_ingestion.ingest_jpeg(
                    jpeg_bytes=jpeg_bytes,
                    device_id=device_id,
                    sequence=seq,
                    client_timestamp=time.time(),
                    receive_ms=recv_ms,
                )
        except asyncio.TimeoutError:
            logger.info(
                "[CAM-STREAM] Idle/stalled client timed out: %s (frames=%d)", peer, conn_frames
            )
        except asyncio.IncompleteReadError:
            logger.info("[CAM-STREAM] Disconnected: %s (frames=%d)", peer, conn_frames)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("[CAM-STREAM] Client error %s: %s", peer, exc)
        finally:
            self._clients.discard(writer)
            self._publish_stats()
            try:
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), timeout=0.5)
            except Exception:
                pass


camera_stream_server = CameraStreamServer()
