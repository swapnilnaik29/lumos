"""Background vision processing pipeline (MediaPipe Pose + MediaPipe Hands).

Reads strictly from CameraIngestionService (hardware-independent).
Processes the latest available frame without backlog.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timezone

import cv2
import mediapipe as mp
import numpy as np

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.services.attention.detector import AttentionDetector
from app.services.camera.ingestion import camera_ingestion
from app.services.display_state import build_display_state_snapshot
from app.services.gestures.detector import GestureDetector
from app.services.posture.detector import PostureDetector
from app.services.presence.detector import PresenceDetector
from app.services.sessions.engine import session_engine
from app.services.synchronization.ws_manager import ws_manager

logger = logging.getLogger(__name__)


class VisionPipeline:
    """Runs MediaPipe Pose and Hands in a background thread."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_broadcast_mono: float = 0.0
        self._inference_device: str = "cpu"

    def start(self, loop: asyncio.AbstractEventLoop, inference_device: str = "cpu") -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._loop = loop
        self._inference_device = inference_device
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="lumos-vision", daemon=True)
        self._thread.start()
        logger.info("VisionPipeline background worker started (MediaPipe Pose + Hands, device=%s)", self._inference_device)

    def stop(self) -> None:
        self._stop_event.set()
        camera_ingestion.notify_shutdown()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        logger.info("VisionPipeline background worker stopped")

    def _emit_ws(self, event_type: str, payload: dict, channels: list[str] | None = None) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(
            ws_manager.broadcast(event_type, payload, channels=channels),
            self._loop,
        )

    def _run_loop(self) -> None:
        settings = get_settings()

        presence_det = PresenceDetector(
            timeout_seconds=settings.presence_timeout_seconds,
            hysteresis_frames=settings.presence_hysteresis_frames,
        )
        posture_det = PostureDetector(
            head_tilt_max_deg=settings.posture_head_tilt_max_deg,
            shoulder_tilt_max_deg=settings.posture_shoulder_tilt_max_deg,
            torso_incline_max_deg=settings.posture_torso_incline_max_deg,
            hysteresis_frames=settings.posture_hysteresis_frames,
            gap_tolerance_seconds=settings.posture_gap_tolerance_seconds,
        )
        attention_det = AttentionDetector(
            yaw_max_deg=settings.attention_yaw_max_deg,
            pitch_max_deg=settings.attention_pitch_max_deg,
            hysteresis_frames=settings.attention_hysteresis_frames,
        )
        gesture_det = GestureDetector(
            palm_arm_seconds=settings.gesture_palm_arm_seconds,
            swipe_min_delta=settings.gesture_swipe_min_delta,
            swipe_cooldown_seconds=settings.gesture_swipe_cooldown_seconds,
            posture_dwell_seconds=settings.gesture_posture_dwell_seconds,
            posture_cooldown_seconds=settings.gesture_posture_cooldown_seconds,
        )

        mp_pose = mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=0,
            smooth_landmarks=True,
            min_detection_confidence=0.45,
            min_tracking_confidence=0.45,
        )
        mp_hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=2,
            model_complexity=0,
            min_detection_confidence=0.45,
            min_tracking_confidence=0.45,
        )

        last_timer_tick = time.monotonic()

        try:
            while not self._stop_event.is_set():
                packet = camera_ingestion.pop_next(timeout=0.25)
                now_mono = time.monotonic()

                if packet is None:
                    if (now_mono - last_timer_tick) >= 1.0:
                        last_timer_tick = now_mono
                        try:
                            with SessionLocal() as db:
                                changed = session_engine.tick(db)
                                if changed or session_engine.get_mode() != "normal":
                                    snap = build_display_state_snapshot(db)
                                    self._emit_ws("state_snapshot", snap, channels=["display", "app"])
                        except Exception as exc:
                            logger.warning("Session tick error (recovered): %s", exc)
                    continue

                try:
                    t_frame_start = time.perf_counter()
                    frame_age_ms = max(0.0, (now_mono - packet.received_monotonic) * 1000.0)

                    t_dec0 = time.perf_counter()
                    arr = np.frombuffer(packet.jpeg_bytes, dtype=np.uint8)
                    frame_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    decode_ms = (time.perf_counter() - t_dec0) * 1000.0

                    if frame_bgr is None:
                        logger.warning("Corrupted JPEG skipped seq=%s device=%s", packet.sequence, packet.device_id)
                        continue

                    frame_bgr = cv2.rotate(frame_bgr, cv2.ROTATE_180)

                    t_res0 = time.perf_counter()
                    h, w = frame_bgr.shape[:2]
                    if w > 320:
                        new_h = max(1, int(h * (320.0 / w)))
                        frame_bgr = cv2.resize(frame_bgr, (320, new_h), interpolation=cv2.INTER_AREA)
                    resize_ms = (time.perf_counter() - t_res0) * 1000.0

                    t_col0 = time.perf_counter()
                    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                    rgb.flags.writeable = False
                    color_ms = (time.perf_counter() - t_col0) * 1000.0

                    t_pose0 = time.perf_counter()
                    pose_res = mp_pose.process(rgb)
                    pose_ms = (time.perf_counter() - t_pose0) * 1000.0

                    t_hand0 = time.perf_counter()
                    hand_res = mp_hands.process(rgb)
                    hands_ms = (time.perf_counter() - t_hand0) * 1000.0

                    landmarks = pose_res.pose_landmarks.landmark if pose_res.pose_landmarks else None
                    person_detected = landmarks is not None

                    pres = presence_det.update(person_detected, now_mono=now_mono)
                    pos = posture_det.evaluate_landmarks(landmarks, now_mono=now_mono)

                    if session_engine.is_attention_enabled():
                        att = attention_det.evaluate_landmarks(landmarks)
                    else:
                        att = attention_det.reset_off()

                    all_hands = (
                        [h.landmark for h in hand_res.multi_hand_landmarks]
                        if hand_res.multi_hand_landmarks
                        else []
                    )
                    gesture = gesture_det.update_hands(all_hands, now_mono=now_mono)

                    inference_ms = resize_ms + color_ms + pose_ms + hands_ms

                    t_db0 = time.perf_counter()
                    ws_ms = 0.0
                    with SessionLocal() as db:
                        flags = session_engine.process_vision_observation(
                            db=db,
                            present=pres.present,
                            posture_state=pos.state,
                            posture_reason=pos.reason,
                            posture_quality=pos.quality,
                            attention_state=att.state,
                            attention_reason=att.reason,
                            inference_ms=inference_ms,
                        )

                        if gesture is not None:
                            self._handle_gesture(db, gesture.name)

                        db_ms = (time.perf_counter() - t_db0) * 1000.0

                        if (
                            flags["mode_changed"]
                            or flags["focus_changed"]
                            or (now_mono - self._last_broadcast_mono) >= 0.5
                        ):
                            t_ws0 = time.perf_counter()
                            self._last_broadcast_mono = now_mono
                            last_timer_tick = now_mono
                            snap = build_display_state_snapshot(db)
                            self._emit_ws("state_snapshot", snap, channels=["display", "app"])
                            ws_ms = (time.perf_counter() - t_ws0) * 1000.0

                    total_ms = frame_age_ms + ((time.perf_counter() - t_frame_start) * 1000.0)
                    camera_ingestion.record_processing_metrics(
                        frame_age_ms=frame_age_ms,
                        decode_ms=decode_ms,
                        resize_ms=resize_ms,
                        color_ms=color_ms,
                        pose_ms=pose_ms,
                        hands_ms=hands_ms,
                        db_ms=db_ms,
                        ws_ms=ws_ms,
                        inference_ms=inference_ms,
                        total_ms=total_ms,
                    )

                    del rgb, frame_bgr, arr
                except Exception as frame_exc:
                    logger.warning(
                        "Vision frame processing error seq=%s (worker recovered): %s",
                        packet.sequence,
                        frame_exc,
                    )

        finally:
            mp_pose.close()
            mp_hands.close()

    def _handle_gesture(self, db, gesture_name: str) -> None:
        if gesture_name.startswith("swipe_"):
            direction = gesture_name.replace("swipe_", "")
            session_engine.latest_gesture = gesture_name
            session_engine.latest_gesture_status = "accepted"
            self._emit_ws(
                "gesture_navigation",
                {"direction": direction, "gesture": gesture_name},
                channels=["display"],
            )
            logger.info("Gesture navigation emitted: %s", gesture_name)
        elif gesture_name == "heart":
            session_engine.latest_gesture = "heart"
            session_engine.latest_gesture_status = "heart_detected"
            self._emit_ws(
                "gesture_feedback",
                {
                    "gesture": "heart",
                    "allowed": True,
                    "enabled": True,
                    "status": "heart_detected",
                    "animation": "heart",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                channels=["display", "app"],
            )
            logger.info("Two-hand heart gesture detected")
        elif gesture_name == "hand_phone":
            session_engine.latest_gesture = "hand_phone"
            session_engine.latest_gesture_status = "hand_phone_detected"
            self._emit_ws(
                "gesture_feedback",
                {
                    "gesture": "hand_phone",
                    "allowed": True,
                    "enabled": True,
                    "status": "hand_phone_detected",
                    "animation": "hand_phone",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                channels=["display", "app"],
            )
            logger.info("Hand phone (shaka) gesture detected")
        elif gesture_name == "nice_sign":
            session_engine.latest_gesture = "nice_sign"
            session_engine.latest_gesture_status = "nice_sign_detected"
            self._emit_ws(
                "gesture_feedback",
                {
                    "gesture": "nice_sign",
                    "allowed": True,
                    "enabled": True,
                    "status": "nice_sign_detected",
                    "animation": "nice_sign",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                channels=["display", "app"],
            )
            logger.info("Gesture detected: nice_sign")
        elif gesture_name in ("posture_toggle", "posture_on", "posture_off"):
            req_enable = None if gesture_name == "posture_toggle" else (gesture_name == "posture_on")
            allowed, status_msg, new_enabled = session_engine.apply_posture_gesture(db, enable=req_enable)
            self._emit_ws(
                "gesture_feedback",
                {
                    "gesture": gesture_name,
                    "allowed": allowed,
                    "enabled": new_enabled,
                    "status": status_msg,
                    "animation": "activation" if (allowed and new_enabled) else ("water_ripple" if allowed else "rejected"),
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                channels=["display", "app"],
            )
            if allowed:
                snap = build_display_state_snapshot(db)
                self._emit_ws("state_snapshot", snap, channels=["display", "app"])


vision_pipeline = VisionPipeline()
