"""High-throughput UDP JPEG frame receiver for ESP32-CAM streaming.

Packet format (12-byte big-endian header + payload):
  [0..1]   Magic bytes: b"LM"
  [2..5]   uint32 frame_seq
  [6..7]   uint16 total_chunks
  [8..9]   uint16 chunk_index
  [10..11] uint16 payload_len
  [12..]   JPEG chunk bytes
"""

from __future__ import annotations

from collections import deque
import logging
import os
import socket
import struct
import threading
import time

from app.services.camera.ingestion import camera_ingestion, is_newer_sequence

logger = logging.getLogger("lumos.camera.udp")

HEADER_FMT = "!2sIHHH"
HEADER_SIZE = struct.calcsize(HEADER_FMT)  # 12 bytes
MAGIC = b"LM"


class UdpFrameReceiver:
    """Continuously reconstructs UDP frames and pushes complete JPEGs to latest-frame slot."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8001) -> None:
        self.host = host
        self.port = port
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None

    def start(self, host: str | None = None, port: int | None = None) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if host is not None:
            self.host = host
        if port is not None:
            self.port = port
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="lumos-udp-cam", daemon=True)
        self._thread.start()
        logger.info("UdpFrameReceiver listening on %s:%s", self.host, self.port)

    def stop(self) -> None:
        self._stop_event.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run_loop(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
        except Exception:
            pass
        try:
            sock.bind((self.host, self.port))
        except OSError as exc:
            logger.warning("UDP receiver could not bind %s:%s (%s)", self.host, self.port, exc)
            sock.close()
            return
        sock.settimeout(0.5)
        self._sock = sock

        # Max 2 in-flight frame assemblies: [total_chunks, list[bytes|None], filled_count, started_mono]
        assemblies: dict[int, list] = {}
        pkt_ts: deque[float] = deque(maxlen=200)
        udp_packets = 0
        incomplete_frames = 0
        missing_chunks_est = 0
        sequence_gaps = 0
        last_complete_seq: int | None = None
        logged_first = False
        last_stats_push = time.monotonic()

        while not self._stop_event.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break
            except Exception as exc:
                logger.warning("UDP recv error: %s", exc)
                continue

            if not logged_first:
                logged_first = True
                logger.info("[UDP] Receiving camera packets from %s:%s", addr[0], addr[1])

            if len(data) < HEADER_SIZE:
                continue

            magic, frame_seq, total_chunks, chunk_idx, payload_len = struct.unpack(
                HEADER_FMT, data[:HEADER_SIZE]
            )
            if magic != MAGIC or total_chunks == 0 or chunk_idx >= total_chunks:
                continue

            payload = data[HEADER_SIZE : HEADER_SIZE + payload_len]
            if len(payload) != payload_len:
                continue

            now_mono = time.monotonic()
            udp_packets += 1
            pkt_ts.append(now_mono)

            # Expire incomplete frames older than 350ms or superseded by newer sequence
            expired_seqs = [
                seq
                for seq, item in assemblies.items()
                if (is_newer_sequence(frame_seq, seq) and ((frame_seq - seq) & 0xFFFFFFFF) >= 2)
                or (now_mono - item[3]) > 0.35
            ]
            for seq in expired_seqs:
                exp_item = assemblies.pop(seq, None)
                if exp_item is not None:
                    incomplete_frames += 1
                    missing_chunks_est += max(0, exp_item[0] - exp_item[2])

            entry = assemblies.get(frame_seq)
            if entry is None:
                if len(assemblies) >= 2:
                    oldest_seq = min(assemblies.keys())
                    old_item = assemblies.pop(oldest_seq, None)
                    if old_item is not None:
                        incomplete_frames += 1
                        missing_chunks_est += max(0, old_item[0] - old_item[2])
                entry = [total_chunks, [None] * total_chunks, 0, now_mono]
                assemblies[frame_seq] = entry

            if entry[0] != total_chunks:
                assemblies.pop(frame_seq, None)
                incomplete_frames += 1
                continue

            chunks_list = entry[1]
            if chunks_list[chunk_idx] is None:
                chunks_list[chunk_idx] = payload
                entry[2] += 1

            if entry[2] == total_chunks:
                assemblies.pop(frame_seq, None)
                if last_complete_seq is not None and is_newer_sequence(frame_seq, last_complete_seq):
                    gap = ((frame_seq - last_complete_seq) & 0xFFFFFFFF) - 1
                    if 0 < gap < 1000:
                        sequence_gaps += gap
                last_complete_seq = frame_seq

                jpeg_bytes = b"".join(chunks_list)
                recv_ms = (time.monotonic() - entry[3]) * 1000.0
                camera_ingestion.ingest_jpeg(
                    jpeg_bytes=jpeg_bytes,
                    device_id=f"esp32-udp-{addr[0]}",
                    sequence=frame_seq,
                    client_timestamp=time.time(),
                    receive_ms=recv_ms,
                )

            if (now_mono - last_stats_push) >= 1.0:
                last_stats_push = now_mono
                pkt_rate = 0.0
                if len(pkt_ts) >= 2:
                    span = pkt_ts[-1] - pkt_ts[0]
                    if span > 0:
                        pkt_rate = round((len(pkt_ts) - 1) / span, 1)
                camera_ingestion.update_udp_stats(
                    {
                        "udp_packets_received": udp_packets,
                        "udp_packet_rate": pkt_rate,
                        "udp_incomplete_frames": incomplete_frames,
                        "udp_missing_chunks_est": missing_chunks_est,
                        "udp_sequence_gaps": sequence_gaps,
                    }
                )


udp_frame_receiver = UdpFrameReceiver()
