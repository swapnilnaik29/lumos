"""Tests for high-FPS camera ingestion, bounded backpressure queue, real MediaPipe backend, and detectors."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path
import socket
import struct
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import cv2
from fastapi.testclient import TestClient
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import create_app
from app.services.attention.detector import AttentionDetector
from app.services.camera.ingestion import (
    CameraIngestionService,
    RECONNECT_SEQ_RESET_SECONDS,
    camera_ingestion,
    is_newer_sequence,
)
from app.services.camera.stream_server import CameraStreamServer
from app.services.camera.udp_receiver import HEADER_FMT, MAGIC, UdpFrameReceiver
from app.services.gestures.detector import GestureDetector
from app.services.posture.detector import PostureDetector
from app.services.presence.detector import PresenceDetector
from app.services.vision.pipeline import _create_vision_backend, _should_rotate_180


def _make_jpeg(width: int = 320, height: int = 240) -> bytes:
    img = np.zeros((height, width, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (width - 40, height - 40), (180, 210, 240), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _pt(x: float | None, y: float | None, vis: float | None = 0.95, presence: float | None = None):
    return SimpleNamespace(x=x, y=y, z=0.0, visibility=vis, presence=presence)


def _make_pose_landmarks(
    nose=(0.50, 0.28),
    l_eye=(0.47, 0.24),
    r_eye=(0.53, 0.24),
    l_ear=(0.43, 0.25),
    r_ear=(0.57, 0.25),
    l_sh=(0.35, 0.48),
    r_sh=(0.65, 0.48),
    l_hip=(0.38, 0.80),
    r_hip=(0.62, 0.80),
    vis: float | None = 0.95,
    presence: float | None = None,
):
    lms = [_pt(0.5, 0.5, vis=0.0, presence=0.0) for _ in range(33)]
    lms[0] = _pt(*nose, vis=vis, presence=presence)
    lms[2] = _pt(*l_eye, vis=vis, presence=presence)
    lms[5] = _pt(*r_eye, vis=vis, presence=presence)
    lms[7] = _pt(*l_ear, vis=vis, presence=presence)
    lms[8] = _pt(*r_ear, vis=vis, presence=presence)
    lms[11] = _pt(*l_sh, vis=vis, presence=presence)
    lms[12] = _pt(*r_sh, vis=vis, presence=presence)
    lms[23] = _pt(*l_hip, vis=vis, presence=presence)
    lms[24] = _pt(*r_hip, vis=vis, presence=presence)
    return lms


def _make_hand_pose(pose: str, cx: float = 0.5, cy: float = 0.5):
    lm = [_pt(cx, cy, vis=None, presence=0.95) for _ in range(21)]
    lm[0] = _pt(cx, cy + 0.16, vis=None, presence=0.95)  # wrist
    lm[9] = _pt(cx, cy, vis=None, presence=0.95)  # middle_mcp
    lm[17] = _pt(cx + 0.06, cy, vis=None, presence=0.95)  # pinky_mcp
    lm[3] = _pt(cx - 0.04, cy + 0.02, vis=None, presence=0.95)  # thumb_ip
    lm[4] = _pt(cx - 0.05, cy + 0.02, vis=None, presence=0.95)  # thumb_tip

    if pose == "open_palm":
        for pip_idx, tip_idx in [(6, 8), (10, 12), (14, 16), (18, 20)]:
            lm[pip_idx] = _pt(cx, cy - 0.05, vis=None, presence=0.95)
            lm[tip_idx] = _pt(cx, cy - 0.18, vis=None, presence=0.95)
    elif pose == "fist":
        for pip_idx, tip_idx in [(6, 8), (10, 12), (14, 16), (18, 20)]:
            lm[pip_idx] = _pt(cx, cy + 0.02, vis=None, presence=0.95)
            lm[tip_idx] = _pt(cx, cy + 0.07, vis=None, presence=0.95)
    elif pose == "nice_sign":
        lm[4] = _pt(cx - 0.03, cy - 0.04, vis=None, presence=0.95)
        lm[6] = _pt(cx - 0.04, cy - 0.01, vis=None, presence=0.95)
        lm[8] = _pt(cx - 0.02, cy - 0.04, vis=None, presence=0.95)
        for pip_idx, tip_idx in [(10, 12), (14, 16), (18, 20)]:
            lm[pip_idx] = _pt(cx + 0.02, cy - 0.04, vis=None, presence=0.95)
            lm[tip_idx] = _pt(cx + 0.04, cy - 0.17, vis=None, presence=0.95)
    elif pose == "neutral":
        # Ambiguous half-curled resting hand: neither open_palm nor fist
        lm[6] = _pt(cx, cy - 0.02, vis=None, presence=0.95)
        lm[8] = _pt(cx, cy - 0.04, vis=None, presence=0.95)
        lm[10] = _pt(cx, cy + 0.02, vis=None, presence=0.95)
        lm[12] = _pt(cx, cy + 0.05, vis=None, presence=0.95)
        lm[14] = _pt(cx, cy + 0.02, vis=None, presence=0.95)
        lm[16] = _pt(cx, cy + 0.05, vis=None, presence=0.95)
        lm[18] = _pt(cx, cy - 0.02, vis=None, presence=0.95)
        lm[20] = _pt(cx, cy - 0.03, vis=None, presence=0.95)
    return lm


def test_latest_frame_queue_replacement_and_sequence_order():
    svc = CameraIngestionService(max_queue_size=1)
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


def test_bounded_frame_queue_backpressure_under_burst_overload():
    svc = CameraIngestionService(max_queue_size=4)
    jpg = _make_jpeg()

    # Blast 100 frames without consuming -> queue must stay bounded at 4 and drop oldest 96
    for seq in range(1, 101):
        ok, dropped = svc.ingest_jpeg(jpg, "burst-cam", seq, float(seq))
        assert ok is True
        if seq <= 4:
            assert dropped is False
        else:
            assert dropped is True

    stats = svc.get_stats()
    assert stats["queue_depth"] == 4
    assert stats["queue_capacity"] == 4
    assert stats["peak_queue_depth"] == 4
    assert stats["frames_queued"] == 100
    assert stats["frames_dropped_overload"] == 96
    assert stats["overload_active"] is True

    # FIFO pop_next drains the newest 4 kept frames [97, 98, 99, 100]
    seqs = [svc.pop_next(timeout=0.05).sequence for _ in range(4)]
    assert seqs == [97, 98, 99, 100]
    assert svc.pop_next(timeout=0.02) is None

    # Another burst of 20 frames + pop_latest jumps directly to seq=120 (zero stale lag)
    for seq in range(101, 121):
        svc.ingest_jpeg(jpg, "burst-cam", seq, float(seq))

    latest = svc.pop_latest(timeout=0.05)
    assert latest is not None and latest.sequence == 120
    stats2 = svc.get_stats()
    assert stats2["queue_depth"] == 0
    assert stats2["frames_dropped_superseded"] == 3
    assert stats2["frames_dropped_overload"] == 96 + 16


def test_rolling_window_fps_ignores_stale_disconnect_gaps():
    svc = CameraIngestionService()
    now = time.monotonic()
    for i in range(10):
        svc._recent_recv_ts.append(now - 25.0 + i * 0.05)
    for i in range(11):
        svc._recent_recv_ts.append(now - 0.5 + i * 0.05)
    svc._last_received_monotonic = now

    fps = svc.get_fps()
    assert 18.0 <= fps <= 22.0, f"Disconnect gap poisoned rolling FPS: {fps}"

    svc._recent_recv_ts.clear()
    svc._recent_recv_ts.append(now - 12.0)
    svc._recent_recv_ts.append(now - 11.95)
    svc._last_received_monotonic = now - 11.95
    assert svc.get_fps() == 0.0
    assert svc.is_connected() is False


def test_reconnect_sequence_reset_does_not_drop_frames():
    svc = CameraIngestionService()
    jpg = _make_jpeg()

    for seq in range(1, 26):
        ok, _ = svc.ingest_jpeg(jpg, "esp32-cam-10.0.0.5", seq, float(seq))
        assert ok is True
        svc.pop_next(timeout=0.05)

    svc.reset_device_sequence("esp32-cam-10.0.0.5")
    ok_re, drop_re = svc.ingest_jpeg(jpg, "esp32-cam-10.0.0.5", 1, 1.0)
    assert ok_re is True and drop_re is False
    pkt = svc.pop_next(timeout=0.05)
    assert pkt is not None and pkt.sequence == 1

    for seq in range(2, 20):
        svc.ingest_jpeg(jpg, "laptop-cam-01", seq, float(seq))
        svc.pop_next(timeout=0.05)
    svc._last_received_by_device["laptop-cam-01"] = time.monotonic() - (RECONNECT_SEQ_RESET_SECONDS + 0.5)
    ok_after_gap, drop_after_gap = svc.ingest_jpeg(jpg, "laptop-cam-01", 1, 1.0)
    assert ok_after_gap is True and drop_after_gap is False
    pkt2 = svc.pop_next(timeout=0.05)
    assert pkt2 is not None and pkt2.sequence == 1


def test_real_mediapipe_backend_initializes_pose_and_hand_models():
    """Verify real MediaPipe Pose + Hand models load and run (NOT a silent fallback no-op)."""
    backend = _create_vision_backend()
    try:
        assert backend.name in ("mediapipe.tasks", "mediapipe.solutions"), (
            f"Expected real MediaPipe backend, got {backend.name}"
        )
        assert backend.pose_loaded is True
        assert backend.hand_loaded is True
        assert backend.detectors_active is True

        rgb = np.zeros((192, 256, 3), dtype=np.uint8)
        pose_lm = backend.detect_pose(rgb, 33)
        hands_lm = backend.detect_hands(rgb, 33)
        assert pose_lm is None or len(pose_lm) >= 25
        assert isinstance(hands_lm, list)
    finally:
        backend.close()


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

        bad = client.post(
            "/api/v1/camera/frame",
            data={"device_id": "esp32-cam-01", "sequence": "21", "timestamp": "2.1"},
            files={"frame": ("frame.jpg", io.BytesIO(b"bad"), "image/jpeg")},
        )
        assert bad.status_code == 400

        stats = client.get("/api/v1/camera/stats").json()
        assert stats["total_received"] >= 20
        assert stats["queue_depth"] <= stats["queue_capacity"]
        assert stats["queue_capacity"] >= 1
        assert "frames_queued" in stats
        assert "frames_dropped_overload" in stats
        assert "overload_active" in stats
        assert "vision_backend" in stats
        assert "detectors_active" in stats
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
    assert _should_rotate_180("esp32-cam-10.0.0.5", "esp32") is True
    assert _should_rotate_180("esp32-udp-10.0.0.5", "esp32") is True
    assert _should_rotate_180("laptop-cam-01", "esp32") is False
    assert _should_rotate_180("local-cam-127.0.0.1", "esp32") is False
    assert _should_rotate_180("laptop-cam-01", "all") is True
    assert _should_rotate_180("esp32-cam-10.0.0.5", "none") is False

    class _SimulatedParallelBackend:
        name = "test.parallel"
        pose_loaded = True
        hand_loaded = True
        detectors_active = True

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


def test_posture_detector_slouch_lean_head_drop_and_mp_tasks_none_visibility():
    det = PostureDetector(hysteresis_frames=3, gap_tolerance_seconds=1.5)

    # 1. Upright posture with mp.tasks NormalizedLandmark (visibility=None, presence=0.92)
    upright = _make_pose_landmarks(vis=None, presence=0.92)
    res = det.evaluate_landmarks(upright, now_mono=10.0)
    assert res.state == "correct"
    assert res.reason is None
    assert res.quality >= 0.8

    # 2. Forward slouch / head-drop EVEN WHEN HIPS ARE VISIBLE (regression!)
    slouched = _make_pose_landmarks(
        nose=(0.50, 0.44),  # neck_drop_ratio = (0.48 - 0.44) / 0.30 = 0.133 < 0.22
        l_sh=(0.35, 0.48),
        r_sh=(0.65, 0.48),
        l_hip=(0.38, 0.80),
        r_hip=(0.62, 0.80),
        vis=None,
        presence=0.92,
    )
    det.evaluate_landmarks(slouched, now_mono=10.1)
    det.evaluate_landmarks(slouched, now_mono=10.2)
    res_slouch = det.evaluate_landmarks(slouched, now_mono=10.3)
    assert res_slouch.state == "incorrect"
    assert res_slouch.reason is not None and "slouching_torso" in res_slouch.reason

    # 3. Recovery hysteresis back to upright requires 3 consecutive good frames
    assert det.evaluate_landmarks(upright, now_mono=10.4).state == "incorrect"
    assert det.evaluate_landmarks(upright, now_mono=10.5).state == "incorrect"
    res_rec = det.evaluate_landmarks(upright, now_mono=10.6)
    assert res_rec.state == "correct"

    # 4. Brief occlusion within gap_tolerance keeps state AND non-zero quality
    res_gap = det.evaluate_landmarks(None, now_mono=11.0)
    assert res_gap.state == "correct"
    assert res_gap.quality >= 0.8

    # 5. Extended occlusion past gap_tolerance decays to unknown
    res_lost = det.evaluate_landmarks(None, now_mono=13.0)
    assert res_lost.state == "unknown"


def test_attention_detector_yaw_pitch_gap_tolerance_and_recovery():
    det = AttentionDetector(yaw_max_deg=28.0, pitch_max_deg=22.0, hysteresis_frames=3, gap_tolerance_seconds=1.0)

    # 1. Attentive forward gaze with mp.tasks visibility=None
    forward = _make_pose_landmarks(vis=None, presence=0.95)
    assert det.evaluate_landmarks(forward, now_mono=20.0).state == "attentive"

    # 2. Looking away sideways (yaw > 28 deg)
    turned = _make_pose_landmarks(nose=(0.56, 0.28), l_ear=(0.43, 0.25), r_ear=(0.57, 0.25), vis=None, presence=0.95)
    det.evaluate_landmarks(turned, now_mono=20.1)
    det.evaluate_landmarks(turned, now_mono=20.2)
    res_yaw = det.evaluate_landmarks(turned, now_mono=20.3)
    assert res_yaw.state == "inattentive"
    assert res_yaw.reason is not None and "looking_away_sideways" in res_yaw.reason

    # 3. Looking sharply down (pitch away)
    pitched = _make_pose_landmarks(nose=(0.50, 0.36), l_eye=(0.47, 0.24), r_eye=(0.53, 0.24), vis=None, presence=0.95)
    res_pitch = det.evaluate_landmarks(pitched, now_mono=20.4)
    assert res_pitch.state == "inattentive"
    assert res_pitch.reason is not None and "head_pitched_away" in res_pitch.reason

    # 4. Recover to attentive
    det.evaluate_landmarks(forward, now_mono=20.5)
    det.evaluate_landmarks(forward, now_mono=20.6)
    assert det.evaluate_landmarks(forward, now_mono=20.7).state == "attentive"

    # 5. Brief 1-frame loss within gap_tolerance keeps attentive; >1.0s transitions to unknown
    assert det.evaluate_landmarks(None, now_mono=21.2).state == "attentive"
    assert det.evaluate_landmarks(None, now_mono=22.0).state == "unknown"

    # 6. reset_off returns attention_disabled
    off = det.reset_off()
    assert off.state == "unknown" and off.reason == "attention_disabled"


def test_presence_detector_hysteresis_grace_timeout_and_reset():
    det = PresenceDetector(timeout_seconds=4.0, hysteresis_frames=3)
    assert det.update(True, now_mono=1.0).present is False
    assert det.update(True, now_mono=1.1).present is False
    assert det.update(True, now_mono=1.2).present is True

    # Brief absence within 4.0s grace stays present
    assert det.update(False, now_mono=3.5).present is True
    # Absence >= 4.0s transitions to absent
    assert det.update(False, now_mono=5.3).present is False

    # Reset clears state cleanly
    det.update(True, now_mono=6.0)
    det.update(True, now_mono=6.1)
    det.update(True, now_mono=6.2)
    assert det.reset().present is False


def test_gesture_detector_multihand_selection_and_none_coords():
    det = GestureDetector(posture_dwell_seconds=0.2, gesture_dwell_seconds=0.15)

    # 1. None/NaN landmarks from mp.tasks do not crash
    bad_hand = [_pt(None, float("nan"), vis=None) for _ in range(21)]
    assert det.update_hands([bad_hand], now_mono=0.1) is None

    # 2. Multi-hand: resting neutral hand in slot 0, raised fist in slot 1 -> MUST detect fist!
    resting = _make_hand_pose("neutral", cx=0.3, cy=0.75)
    raised_fist = _make_hand_pose("fist", cx=0.7, cy=0.35)
    assert det.update_hands([resting, raised_fist], now_mono=0.2) is None
    ev = det.update_hands([resting, raised_fist], now_mono=0.45)
    assert ev is not None and ev.name == "posture_toggle"

    # 3. Vertical swipe_up after open-palm arming (works even with small now_mono!)
    det2 = GestureDetector(palm_arm_seconds=0.5, swipe_min_delta=0.09, swipe_cooldown_seconds=1.0)
    assert det2.update(_make_hand_pose("open_palm", 0.5, 0.75), now_mono=0.1) is None
    assert det2.update(_make_hand_pose("open_palm", 0.5, 0.72), now_mono=0.65) is None
    ev_up = det2.update(_make_hand_pose("open_palm", 0.5, 0.25), now_mono=0.80)
    assert ev_up is not None and ev_up.name == "swipe_up"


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
            _reader, writer = await asyncio.open_connection("127.0.0.1", 18003)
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

            _r1, w1 = await asyncio.open_connection("127.0.0.1", 18004)
            for _ in range(10):
                w1.write(hdr + jpg)
                await w1.drain()
            w1.close()
            await w1.wait_closed()
            await asyncio.sleep(0.08)

            _r2, w2 = await asyncio.open_connection("127.0.0.1", 18004)
            for _ in range(10):
                w2.write(hdr + jpg)
                await w2.drain()
            await asyncio.sleep(0.1)

            after = camera_ingestion.get_stats()["total_received"]
            assert after - before >= 20, f"Frames dropped across reconnect: {after - before}"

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
    lm = _make_hand_pose("nice_sign", cx=0.5, cy=0.6)

    assert det.update(lm, now_mono=10.0) is None
    assert det.update(None, now_mono=10.1) is None
    assert det.update(lm, now_mono=10.5) is None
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
