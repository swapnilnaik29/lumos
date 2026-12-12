"""Tests for high-FPS camera ingestion, latest-frame slot, TCP/UDP reconnects, and vision pipeline."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
import socket
import struct
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

import cv2
from fastapi.testclient import TestClient
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app
from app.services.camera.ingestion import (
    CameraIngestionService,
    RECONNECT_SEQ_RESET_SECONDS,
    camera_ingestion,
    is_newer_sequence,
)
from app.services.camera.stream_server import CameraStreamServer
from app.services.camera.udp_receiver import HEADER_FMT, MAGIC, UdpFrameReceiver
from app.services.gestures.detector import GestureDetector
from app.services.vision.pipeline import _should_rotate_180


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

    # Reboot reset: seq=1 after seq=100
    svc.ingest_jpeg(jpg, "esp32-cam-01", 100, 10.0)
    svc.pop_next(timeout=0.1)
    ok_reboot, drop_reboot = svc.ingest_jpeg(jpg, "esp32-cam-01", 1, 0.1)
    assert ok_reboot is True and drop_reboot is False


def test_rolling_window_fps_ignores_stale_disconnect_gaps():
    svc = CameraIngestionService()
    # Simulate frames sent 20 seconds ago, then a 20s disconnect, then fresh 20 FPS burst
    now = time.monotonic()
    for i in range(10):
        svc._recent_recv_ts.append(now - 25.0 + i * 0.05)
    for i in range(11):
        svc._recent_recv_ts.append(now - 0.5 + i * 0.05)
    svc._last_received_monotonic = now

    fps = svc.get_fps()
    assert 18.0 <= fps <= 22.0, f"Disconnect gap poisoned rolling FPS: {fps}"

    # When camera goes stale (> camera_stale_seconds), FPS must drop to 0.0
    svc._recent_recv_ts.clear()
    svc._recent_recv_ts.append(now - 12.0)
    svc._recent_recv_ts.append(now - 11.95)
    svc._last_received_monotonic = now - 11.95
    assert svc.get_fps() == 0.0
    assert svc.is_connected() is False


def test_reconnect_sequence_reset_does_not_drop_frames():
    svc = CameraIngestionService()
    jpg = _make_jpeg()

    # Send 25 frames (previously prev_seq=25 <= 50 caused frames 1..25 on reconnect to be dropped!)
    for seq in range(1, 26):
        ok, _ = svc.ingest_jpeg(jpg, "esp32-cam-10.0.0.5", seq, float(seq))
        assert ok is True
        svc.pop_next(timeout=0.05)

    # Explicit reset on TCP reconnect
    svc.reset_device_sequence("esp32-cam-10.0.0.5")
    ok_re, drop_re = svc.ingest_jpeg(jpg, "esp32-cam-10.0.0.5", 1, 1.0)
    assert ok_re is True and drop_re is False
    pkt = svc.pop_next(timeout=0.05)
    assert pkt is not None and pkt.sequence == 1

    # Idle timeout reconnect (> RECONNECT_SEQ_RESET_SECONDS) also accepts seq=1 cleanly
    for seq in range(2, 20):
        svc.ingest_jpeg(jpg, "laptop-cam-01", seq, float(seq))
        svc.pop_next(timeout=0.05)
    svc._last_received_by_device["laptop-cam-01"] = time.monotonic() - (RECONNECT_SEQ_RESET_SECONDS + 0.5)
    ok_after_gap, drop_after_gap = svc.ingest_jpeg(jpg, "laptop-cam-01", 1, 1.0)
    assert ok_after_gap is True and drop_after_gap is False
    pkt2 = svc.pop_next(timeout=0.05)
    assert pkt2 is not None and pkt2.sequence == 1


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


def test_raw_jpeg_http_ingestion_and_no_cache_latest():
    jpg = _make_jpeg(320, 240)
    app = create_app()
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/camera/frame",
            content=jpg,
            headers={
                "Content-Type": "image/jpeg",
                "X-Device-Id": "laptop-cam-raw",
                "X-Sequence": "1",
                "X-Timestamp": "100.5",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["accepted"] is True
        assert body["device_id"] == "laptop-cam-raw"
        assert body["sequence"] == 1

        latest = client.get("/api/v1/camera/latest.jpg")
        assert latest.status_code == 200
        assert latest.content == jpg
        assert "no-cache" in latest.headers.get("cache-control", "").lower()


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
            time.sleep(0.25)
            client.post(
                "/api/v1/camera/frame",
                data={"device_id": "esp32-cam-01", "sequence": "202", "timestamp": "20.2"},
                files={"frame": ("frame.jpg", io.BytesIO(jpg), "image/jpeg")},
            )
            time.sleep(0.35)

        after_proc = camera_ingestion.get_stats()["total_processed"]
        assert after_proc > before_proc


def test_vision_pipeline_parallel_inference_fps_and_rotation_policy():
    # Verify rotation policy fixes laptop webcam upside-down bug
    assert _should_rotate_180("esp32-cam-10.0.0.5", "esp32") is True
    assert _should_rotate_180("esp32-udp-10.0.0.5", "esp32") is True
    assert _should_rotate_180("laptop-cam-01", "esp32") is False
    assert _should_rotate_180("local-cam-127.0.0.1", "esp32") is False
    assert _should_rotate_180("laptop-cam-01", "all") is True
    assert _should_rotate_180("esp32-cam-10.0.0.5", "none") is False

    # Verify parallel pose+hands execution & decoupled DB achieves high throughput (>20 FPS)
    # even with 15ms pose + 15ms hands inference (sequential + DB would drop much lower).
    class _SimulatedParallelBackend:
        name = "test.parallel"

        def detect_pose(self, _rgb, _ts_ms):
            time.sleep(0.015)
            return None

        def detect_hands(self, _rgb, _ts_ms):
            time.sleep(0.015)
            return []

        def close(self):
            return None

    jpg = _make_jpeg(320, 240)
    with patch("app.services.vision.pipeline._create_vision_backend", return_value=_SimulatedParallelBackend()):
        app = create_app()
        with TestClient(app):
            before = camera_ingestion.get_stats()["total_processed"]
            t0 = time.perf_counter()
            frames_to_send = 20
            for seq in range(1, frames_to_send + 1):
                camera_ingestion.ingest_jpeg(jpg, "laptop-cam-perf", seq, time.time())
                # Wait briefly so worker consumes each frame rather than coalescing all 20
                deadline = time.perf_counter() + 0.15
                while camera_ingestion.get_stats()["total_processed"] < before + seq:
                    if time.perf_counter() > deadline:
                        break
                    time.sleep(0.002)
            elapsed = time.perf_counter() - t0
            processed = camera_ingestion.get_stats()["total_processed"] - before
            achieved_fps = processed / max(elapsed, 1e-6)
            assert processed >= 18, f"Expected >=18 processed frames, got {processed}"
            assert achieved_fps >= 20.0, f"Vision pipeline FPS too low: {achieved_fps:.1f} FPS"


def test_udp_frame_receiver_reassembles_and_enqueues():
    jpg = _make_jpeg(320, 240)
    rx = UdpFrameReceiver(host="127.0.0.1", port=18001)
    rx.start()
    try:
        assert rx.is_running is True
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
    jpg = _make_jpeg(320, 240)

    async def _run():
        srv = CameraStreamServer()
        await srv.start(host="127.0.0.1", port=18003)
        try:
            assert srv.is_running is True
            reader, writer = await asyncio.open_connection("127.0.0.1", 18003)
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


def test_tcp_stream_server_reconnect_and_clean_stop_with_active_client():
    jpg = _make_jpeg(320, 240)

    async def _run():
        srv = CameraStreamServer()
        await srv.start(host="127.0.0.1", port=18004)
        try:
            before = camera_ingestion.get_stats()["total_received"]
            hdr = struct.pack("!I", len(jpg))

            # Connection 1: send 10 frames and disconnect
            _r1, w1 = await asyncio.open_connection("127.0.0.1", 18004)
            for _ in range(10):
                w1.write(hdr + jpg)
                await w1.drain()
            w1.close()
            await w1.wait_closed()
            await asyncio.sleep(0.08)

            # Connection 2 (reconnect from same IP): send 10 more frames -> ALL 10 must be accepted
            _r2, w2 = await asyncio.open_connection("127.0.0.1", 18004)
            for _ in range(10):
                w2.write(hdr + jpg)
                await w2.drain()
            await asyncio.sleep(0.1)

            after = camera_ingestion.get_stats()["total_received"]
            assert after - before >= 20, f"Frames dropped across reconnect: {after - before}"

            # Stop server WHILE client w2 is still connected — must NOT hang!
            t_stop = time.perf_counter()
            await srv.stop()
            stop_dt = time.perf_counter() - t_stop
            assert stop_dt < 1.5, f"CameraStreamServer.stop() hung for {stop_dt:.2f}s"
            assert srv.is_running is False
            try:
                w2.close()
            except Exception:
                pass
        finally:
            await srv.stop()

    asyncio.run(_run())


def test_gesture_detector_resets_nice_sign_when_hand_disappears():
    det = GestureDetector(gesture_dwell_seconds=0.2, gesture_cooldown_seconds=0.5)

    def _pt(x: float, y: float):
        return SimpleNamespace(x=x, y=y, z=0.0)

    # Construct 21 hand landmarks forming a nice/OK sign (thumb tip meets index tip, middle/ring/pinky extended)
    lm = [_pt(0.5, 0.8) for _ in range(21)]
    lm[det.WRIST] = _pt(0.5, 0.8)
    lm[det.MIDDLE_MCP] = _pt(0.5, 0.6)
    lm[det.THUMB_IP] = _pt(0.46, 0.65)
    lm[det.THUMB_TIP] = _pt(0.45, 0.55)
    lm[det.INDEX_PIP] = _pt(0.46, 0.60)
    lm[det.INDEX_TIP] = _pt(0.45, 0.55)  # touches thumb tip
    lm[det.MIDDLE_PIP] = _pt(0.50, 0.55)
    lm[det.MIDDLE_TIP] = _pt(0.50, 0.35)
    lm[det.RING_PIP] = _pt(0.55, 0.57)
    lm[det.RING_TIP] = _pt(0.56, 0.37)
    lm[det.PINKY_MCP] = _pt(0.60, 0.63)
    lm[det.PINKY_PIP] = _pt(0.61, 0.58)
    lm[det.PINKY_TIP] = _pt(0.63, 0.40)

    assert det.update(lm, now_mono=10.0) is None
    # Hand disappears -> nice_sign dwell timer MUST reset
    assert det.update(None, now_mono=10.1) is None
    # Hand briefly flashes at 10.5s (would falsely fire if timer wasn't reset!)
    assert det.update(lm, now_mono=10.5) is None
    # Held continuously for >= 0.2s -> fires properly
    ev = det.update(lm, now_mono=10.75)
    assert ev is not None and ev.name == "nice_sign"


def test_laptop_camera_publisher_tcp_streaming_and_config():
    laptop_dir = str(Path(__file__).resolve().parents[2] / "laptop_camera")
    if laptop_dir not in sys.path:
        sys.path.insert(0, laptop_dir)

    from camera_config import CameraPublisherConfig
    from camera_publisher import LaptopCameraPublisher, LatestJpegSlot

    cfg = CameraPublisherConfig(
        backend_url="http://127.0.0.1:8000",
        stream_port=18005,
        transport="tcp",
        target_fps=20.0,
    )
    assert cfg.backend_host == "127.0.0.1"
    assert cfg.stream_port == 18005

    jpg = _make_jpeg(320, 240)
    pub = LaptopCameraPublisher(cfg)

    async def _run():
        srv = CameraStreamServer()
        await srv.start(host="127.0.0.1", port=18005)
        import threading

        up_thread = threading.Thread(target=pub._upload_loop, daemon=True)
        up_thread.start()
        try:
            before = camera_ingestion.get_stats()["total_received"]
            for seq in range(1, 6):
                with pub._slot_lock:
                    pub._latest = LatestJpegSlot(sequence=seq, timestamp=time.time(), jpeg_bytes=jpg)
                    pub._slot_event.set()
                await asyncio.sleep(0.03)
            await asyncio.sleep(0.1)
            after = camera_ingestion.get_stats()["total_received"]
            assert after - before >= 4, f"Expected TCP publisher frames ingested, got {after - before}"
            assert camera_ingestion.get_stats()["active_device_id"] == "local-cam-127.0.0.1"
        finally:
            pub.stop()
            up_thread.join(timeout=2.0)
            await srv.stop()

    asyncio.run(_run())

