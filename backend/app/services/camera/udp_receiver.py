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
MAX_TOTAL_CHUNKS = 512


class UdpFrameReceiver:
    """Continuously reconstructs UDP frames and pushes complete JPEGs to latest-frame slot."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8001) -> None:
        self.host = host
        self.port = port
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sock: socket.socket | None = None
        self._bind_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and self._sock is not None

    def start(self, host: str | None = None, port: int | None = None) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if host is not None:
            self.host = host
        if port is not None:
            self.port = port
        self._stop_event.clear()
        self._bind_error = None

        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if os.name != "nt":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024 * 1024)
        except OSError:
            pass
        try:
            sock.bind((self.host, self.port))
        except OSError as exc:
            self._bind_error = str(exc)
            logger.warning("UDP receiver could not bind %s:%s (%s)", self.host, self.port, exc)
            sock.close()
            self._sock = None
            return

        sock.settimeout(0.5)
        self._sock = sock
        self._thread = threading.Thread(target=self._run_loop, name="lumos-udp-cam", daemon=True)
        self._thread.start()
        logger.info("UdpFrameReceiver listening on %s:%s", self.host, self.port)

    def stop(self) -> None:
        self._stop_event.set()
        sock = self._sock
        self._sock = None
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return

        # Max 2 in-flight frame assemblies per sender:
        # key=(sender_ip, frame_seq) -> [total_chunks, list[bytes|None], filled_count, started_mono]
        assemblies: dict[tuple[str, int], list] = {}
        pkt_ts: deque[float] = deque(maxlen=200)
        udp_packets = 0
        incomplete_frames = 0
        missing_chunks_est = 0
        sequence_gaps = 0
        last_complete_seq_by_ip: dict[str, int] = {}
        logged_first = False
        last_stats_push = time.monotonic()

        try:
            while not self._stop_event.is_set():
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    continue
                except OSError as exc:
                    if self._stop_event.is_set():
                        break
                    # Handle transient ICMP/WSAECONNRESET errors on UDP sockets without dying
                    logger.debug("Transient UDP recv OSError (ignored): %s", exc)
                    continue
                except Exception as exc:
                    logger.warning("UDP recv error: %s", exc)
                    continue

                sender_ip = addr[0]
                if not logged_first:
                    logged_first = True
                    logger.info("[UDP] Receiving camera packets from %s:%s", sender_ip, addr[1])

                if len(data) < HEADER_SIZE:
                    continue

                magic, frame_seq, total_chunks, chunk_idx, payload_len = struct.unpack(
                    HEADER_FMT, data[:HEADER_SIZE]
                )
                if (
                    magic != MAGIC
                    or total_chunks == 0
                    or total_chunks > MAX_TOTAL_CHUNKS
                    or chunk_idx >= total_chunks
                    or payload_len == 0
                ):
                    continue

                payload = data[HEADER_SIZE : HEADER_SIZE + payload_len]
                if len(payload) != payload_len:
                    continue

                now_mono = time.monotonic()
                udp_packets += 1
                pkt_ts.append(now_mono)

                # Expire incomplete frames older than 350ms or superseded by a newer sequence from same sender
                expired_keys = [
                    key
                    for key, item in assemblies.items()
                    if (now_mono - item[3]) > 0.35
                    or (
                        key[0] == sender_ip
                        and is_newer_sequence(frame_seq, key[1])
                        and ((frame_seq - key[1]) & 0xFFFFFFFF) >= 2
                    )
                ]
                for key in expired_keys:
                    exp_item = assemblies.pop(key, None)
                    if exp_item is not None:
                        incomplete_frames += 1
                        missing_chunks_est += max(0, exp_item[0] - exp_item[2])

                asm_key = (sender_ip, frame_seq)
                entry = assemblies.get(asm_key)
                if entry is None:
                    # Keep at most 4 assemblies globally (evict oldest by arrival timestamp, rollover-safe)
                    if len(assemblies) >= 4:
                        oldest_key = min(assemblies.items(), key=lambda kv: kv[1][3])[0]
                        old_item = assemblies.pop(oldest_key, None)
                        if old_item is not None:
                            incomplete_frames += 1
                            missing_chunks_est += max(0, old_item[0] - old_item[2])
                    entry = [total_chunks, [None] * total_chunks, 0, now_mono]
                    assemblies[asm_key] = entry

                if entry[0] != total_chunks:
                    assemblies.pop(asm_key, None)
                    incomplete_frames += 1
                    continue

                chunks_list = entry[1]
                if chunks_list[chunk_idx] is None:
                    chunks_list[chunk_idx] = payload
                    entry[2] += 1

                if entry[2] == total_chunks:
                    assemblies.pop(asm_key, None)
                    prev_seq = last_complete_seq_by_ip.get(sender_ip)
                    if prev_seq is not None and is_newer_sequence(frame_seq, prev_seq):
                        gap = ((frame_seq - prev_seq) & 0xFFFFFFFF) - 1
                        if 0 < gap < 1000:
                            sequence_gaps += gap
                    last_complete_seq_by_ip[sender_ip] = frame_seq

                    jpeg_bytes = b"".join(chunks_list)
                    recv_ms = (time.monotonic() - entry[3]) * 1000.0
                    camera_ingestion.ingest_jpeg(
                        jpeg_bytes=jpeg_bytes,
                        device_id=f"esp32-udp-{sender_ip}",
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
        finally:
            try:
                sock.close()
            except Exception:
                pass
            if self._sock is sock:
                self._sock = None


udp_frame_receiver = UdpFrameReceiver()
