"""Tests for optimized 10 FPS camera ingestion, latest-frame queue, and worker recovery."""

from __future__ import annotations

import io
from pathlib import Path
import sys
import time
from unittest.mock import patch

import cv2
from fastapi.testclient import TestClient
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app
from app.services.camera.ingestion import CameraIngestionService, camera_ingestion, is_newer_sequence


def _make_jpeg(width: int = 320, height: int = 240) -> bytes:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (width - 40, height - 40), (180, 210, 240), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def test_latest_frame_queue_replacement_and_sequence_order():
    svc = CameraIngestionService()
    jpg = _make_jpeg()

    # Invalid JPEG rejected
    ok_bad, _ = svc.ingest_jpeg(b"not-a-jpeg", "esp32-cam-01", 1, 1.0)
    assert ok_bad is False

    # Frame 1 accepted
    ok1, drop1 = svc.ingest_jpeg(jpg, "esp32-cam-01", 10, 1.0)
    assert ok1 is True and drop1 is False

    # Frame 2 arrives before worker pops Frame 1 -> Frame 1 discarded
    ok2, drop2 = svc.ingest_jpeg(jpg, "esp32-cam-01", 11, 1.1)
    assert ok2 is True and drop2 is True

    # Out-of-order stale frame seq=9 ignored/dropped
    ok_stale, drop_stale = svc.ingest_jpeg(jpg, "esp32-cam-01", 9, 0.9)
    assert ok_stale is True and drop_stale is True

    pkt = svc.pop_next(timeout=0.1)
    assert pkt is not None
    assert pkt.sequence == 11
    assert svc.get_stats()["pending_queue_size"] == 0

    # Reboot reset: seq=1 after seq=11 (>50? No, let's test seq=100 -> seq=1 reboot)
    svc.ingest_jpeg(jpg, "esp32-cam-01", 100, 10.0)
    svc.pop_next(timeout=0.1)
    ok_reboot, drop_reboot = svc.ingest_jpeg(jpg, "esp32-cam-01", 1, 0.1)
    assert ok_reboot is True and drop_reboot is False


def test_continuous_10fps_http_reception_and_stats():
    jpg = _make_jpeg(320, 240)
    app = create_app()
    with TestClient(app) as client:
        latencies_ms: list[float] = []
        for seq in range(1, 21):
            t0 = time.perf_counter()
            resp = client.post(
                "/api/v1/camera/frame",
                data={"device_id": "esp32-cam-01", "sequence": str(seq), "timestamp": str(seq * 0.1)},
                files={"frame": ("frame.jpg", io.BytesIO(jpg), "image/jpeg")},
            )
            dt_ms = (time.perf_counter() - t0) * 1000.0
            latencies_ms.append(dt_ms)
            assert resp.status_code == 200
            assert resp.json()["accepted"] is True

        avg_ms = sum(latencies_ms) / len(latencies_ms)
        assert avg_ms < 50.0, f"HTTP ack too slow: {avg_ms:.1f}ms"

        # Invalid JPEG via HTTP
        bad = client.post(
            "/api/v1/camera/frame",
            data={"device_id": "esp32-cam-01", "sequence": "21", "timestamp": "2.1"},
            files={"frame": ("frame.jpg", io.BytesIO(b"bad"), "image/jpeg")},
        )
        assert bad.status_code == 400

        stats = client.get("/api/v1/camera/stats").json()
        assert stats["total_received"] >= 20
        assert stats["pending_queue_size"] <= 1
        assert "avg_receive_ms" in stats
        assert "received_fps" in stats
        assert "processed_fps" in stats


def test_vision_worker_recovers_after_frame_exception():
    jpg = _make_jpeg(320, 240)
    app = create_app()
    with TestClient(app) as client:
        before_proc = camera_ingestion.get_stats()["total_processed"]

        # Inject a transient exception on first cv2.cvtColor call, then let real cv2.cvtColor run
        real_cvt = cv2.cvtColor
        calls = {"n": 0}

        def flaky_cvt(src, code):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("Simulated transient inference failure")
            return real_cvt(src, code)

        with patch("app.services.vision.pipeline.cv2.cvtColor", side_effect=flaky_cvt):
            client.post(
                "/api/v1/camera/frame",
                data={"device_id": "esp32-cam-01", "sequence": "201", "timestamp": "20.1"},
                files={"frame": ("frame.jpg", io.BytesIO(jpg), "image/jpeg")},
            )
            time.sleep(0.35)
            client.post(
                "/api/v1/camera/frame",
                data={"device_id": "esp32-cam-01", "sequence": "202", "timestamp": "20.2"},
                files={"frame": ("frame.jpg", io.BytesIO(jpg), "image/jpeg")},
            )
            time.sleep(0.5)

        after_proc = camera_ingestion.get_stats()["total_processed"]
        assert after_proc > before_proc


def test_udp_frame_receiver_reassembles_and_enqueues():
    import socket
    import struct
    from app.services.camera.udp_receiver import HEADER_FMT, MAGIC, UdpFrameReceiver

    jpg = _make_jpeg(320, 240)
    rx = UdpFrameReceiver(host="127.0.0.1", port=18001)
    rx.start()
    try:
        before = camera_ingestion.get_stats()["total_received"]
        chunk_size = 1380
        chunks = [jpg[i : i + chunk_size] for i in range(0, len(jpg), chunk_size)]
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for idx, chunk in enumerate(chunks):
            pkt = struct.pack(HEADER_FMT, MAGIC, 555, len(chunks), idx, len(chunk)) + chunk
            sock.sendto(pkt, ("127.0.0.1", 18001))
        sock.close()

        time.sleep(0.2)
        after = camera_ingestion.get_stats()["total_received"]
        assert after > before
        latest = camera_ingestion.get_latest_jpeg()
        assert latest == jpg
    finally:
        rx.stop()


def test_sequence_rollover_and_udp_packet_loss_recovery():
    assert is_newer_sequence(1, 0xFFFFFFFF) is True
    assert is_newer_sequence(0xFFFFFFFF, 1) is False
    assert is_newer_sequence(1, 500) is True  # camera reboot

    import socket
    import struct
    from app.services.camera.udp_receiver import HEADER_FMT, MAGIC, UdpFrameReceiver

    jpg = _make_jpeg(320, 240)
    rx = UdpFrameReceiver(host="127.0.0.1", port=18002)
    rx.start()
    try:
        chunk_size = 1380
        chunks = [jpg[i : i + chunk_size] for i in range(0, len(jpg), chunk_size)]
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Send incomplete frame seq=700 (drop last chunk), then complete frame seq=701
        if len(chunks) > 1:
            pkt0 = struct.pack(HEADER_FMT, MAGIC, 700, len(chunks), 0, len(chunks[0])) + chunks[0]
            sock.sendto(pkt0, ("127.0.0.1", 18002))
        for idx, ch in enumerate(chunks):
            pkt = struct.pack(HEADER_FMT, MAGIC, 701, len(chunks), idx, len(ch)) + ch
            sock.sendto(pkt, ("127.0.0.1", 18002))
        sock.close()

        time.sleep(0.25)
        assert camera_ingestion.get_latest_jpeg() == jpg
    finally:
        rx.stop()


def test_dedicated_tcp_camera_stream_server_port_8002():
    import asyncio
    import socket
    import struct
    from app.services.camera.stream_server import CameraStreamServer

    jpg = _make_jpeg(320, 240)

    async def _run():
        srv = CameraStreamServer()
        await srv.start(host="127.0.0.1", port=18002)
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", 18002)
            hdr = struct.pack("!I", len(jpg))
            for _ in range(10):
                writer.write(hdr + jpg)
                await writer.drain()
            writer.close()
            await writer.wait_closed()
            await asyncio.sleep(0.1)
            assert camera_ingestion.get_latest_jpeg() == jpg
        finally:
            await srv.stop()

    asyncio.run(_run())
