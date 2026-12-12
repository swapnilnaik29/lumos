"""Dedicated high-speed TCP JPEG stream server on port 8002.

Separates continuous camera frame ingestion from port 8000 (REST/WebSocket/Voice/MCP)
so camera traffic never overloads control/API traffic.

Wire protocol per frame (big-endian):
  [4 bytes: uint32 jpeg_length] + [jpeg_length bytes: raw JPEG]
"""

from __future__ import annotations

import asyncio
import logging
import struct
import time

from app.services.camera.ingestion import camera_ingestion

logger = logging.getLogger("lumos.camera.stream_server")

MAX_FRAME_BYTES = 512 * 1024  # 512 KB sanity cap


class CameraStreamServer:
    """Asyncio TCP server receiving raw length-prefixed JPEG frames."""

    def __init__(self) -> None:
        self._server: asyncio.AbstractServer | None = None
        self.host: str = "0.0.0.0"
        self.port: int = 8002

    async def start(self, host: str = "0.0.0.0", port: int = 8002) -> None:
        if self._server is not None:
            return
        self.host = host
        self.port = port
        try:
            self._server = await asyncio.start_server(
                self._handle_client,
                host=self.host,
                port=self.port,
                limit=MAX_FRAME_BYTES + 64,
            )
            logger.info("CameraStreamServer listening on %s:%s", self.host, self.port)
        except OSError as exc:
            logger.warning("CameraStreamServer could not bind %s:%s (%s)", self.host, self.port, exc)
            self._server = None

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
            logger.info("CameraStreamServer stopped")

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = writer.get_extra_info("peername")
        peer_ip = peer[0] if isinstance(peer, tuple) and peer else "esp32"
        device_id = f"esp32-cam-{peer_ip}"
        seq = 0
        logger.info("[CAM-STREAM] Connected: %s", peer)
        try:
            while True:
                t0 = time.perf_counter()
                hdr = await reader.readexactly(4)
                (jpeg_len,) = struct.unpack("!I", hdr)
                if jpeg_len == 0 or jpeg_len > MAX_FRAME_BYTES:
                    logger.warning("[CAM-STREAM] Invalid frame size=%s from %s; closing", jpeg_len, peer)
                    break
                jpeg_bytes = await reader.readexactly(jpeg_len)
                recv_ms = (time.perf_counter() - t0) * 1000.0
                seq += 1
                camera_ingestion.ingest_jpeg(
                    jpeg_bytes=jpeg_bytes,
                    device_id=device_id,
                    sequence=seq,
                    client_timestamp=time.time(),
                    receive_ms=recv_ms,
                )
        except asyncio.IncompleteReadError:
            logger.info("[CAM-STREAM] Disconnected: %s (frames=%d)", peer, seq)
        except Exception as exc:
            logger.warning("[CAM-STREAM] Client error %s: %s", peer, exc)
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass


camera_stream_server = CameraStreamServer()
