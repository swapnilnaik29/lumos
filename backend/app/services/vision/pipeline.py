"""Background vision processing pipeline (MediaPipe Pose + Hands).

Reads strictly from CameraIngestionService (hardware-independent).
Processes the latest frame without accumulating backlog and broadcasts
WebSocket state/gesture events to connected clients.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timezone

import cv2
import mediapipe as mp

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
        logger.info("VisionPipeline background worker started (device=%s)", self._inference_device)

    @staticmethod
    def _preprocess_to_rgb(frame_bgr, inference_device: str):
        """Use GPU (OpenCV CUDA / PyTorch CUDA) when verified; fallback to CPU."""
        if inference_device == "cuda":
            try:
                if cv2.cuda.getCudaEnabledDeviceCount() > 0:
                    gpu_mat = cv2.cuda_GpuMat()
                    gpu_mat.upload(frame_bgr)
                    rgb_gpu = cv2.cuda.cvtColor(gpu_mat, cv2.COLOR_BGR2RGB)
                    return rgb_gpu.download()
            except Exception:
                pass
            try:
                import torch  # type: ignore

                if torch.cuda.is_available():
                    t = torch.from_numpy(frame_bgr).to("cuda", non_blocking=True)
                    rgb_t = t[:, :, [2, 1, 0]].contiguous()
                    return rgb_t.cpu().numpy()
            except Exception:
                pass
        return cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

    def stop(self) -> None:
        self._stop_event.set()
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
                    # Periodic session timer tick even when no camera frame arrives
                    if (now_mono - last_timer_tick) >= 1.0:
                        last_timer_tick = now_mono
                        with SessionLocal() as db:
                            changed = session_engine.tick(db)
                            if changed or session_engine.get_mode() != "normal":
                                snap = build_display_state_snapshot(db)
                                self._emit_ws("state_snapshot", snap, channels=["display", "app"])
                    continue

                t0 = time.perf_counter()
                rgb = self._preprocess_to_rgb(packet.frame_bgr, self._inference_device)
                rgb.flags.writeable = False

                pose_res = mp_pose.process(rgb)
                hand_res = mp_hands.process(rgb)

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

                inference_ms = (time.perf_counter() - t0) * 1000.0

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

                    # Broadcast full state snapshot at ~2 Hz or immediately on mode/focus change
                    if (
                        flags["mode_changed"]
                        or flags["focus_changed"]
                        or (now_mono - self._last_broadcast_mono) >= 0.5
                    ):
                        self._last_broadcast_mono = now_mono
                        last_timer_tick = now_mono
                        snap = build_display_state_snapshot(db)
                        self._emit_ws("state_snapshot", snap, channels=["display", "app"])

        except Exception as exc:
            logger.exception("VisionPipeline crashed: %s", exc)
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
        elif gesture_name in ("namaste", "nice_sign"):
            session_engine.latest_gesture = gesture_name
            session_engine.latest_gesture_status = f"{gesture_name}_detected"
            self._emit_ws(
                "gesture_feedback",
                {
                    "gesture": gesture_name,
                    "allowed": True,
                    "enabled": True,
                    "status": f"{gesture_name}_detected",
                    "animation": gesture_name,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
                channels=["display", "app"],
            )
            logger.info("Gesture detected: %s", gesture_name)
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
