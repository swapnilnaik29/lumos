"""Background vision processing pipeline (MediaPipe Pose + MediaPipe Hands).

Reads strictly from CameraIngestionService (hardware-independent).
Processes the latest available frame without backlog:
- Runs MediaPipe Pose and Hands in parallel across threads (releases GIL in C++).
- Uses adaptive idle hand-detection scheduling so empty frames don't burn full palm-detector CPU.
- Decouples SQLite persistence and WebSocket state_snapshot broadcasts into a dedicated
  background sync thread so database commits never stall vision FPS.
- Rotates 180 degrees based on config (`camera_rotate_180`: "esp32" | "all" | "none")
  instead of unconditionally flipping laptop webcams upside down.
- Supports both legacy MediaPipe `mp.solutions` and modern MediaPipe `mp.tasks` APIs
  with a graceful non-crashing fallback when model assets are unavailable.
"""

from __future__ import annotations

import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait as wait_futures
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import threading
import time

import cv2
import numpy as np

try:
    import mediapipe as mp
except Exception:  # pragma: no cover - optional runtime guard
    mp = None  # type: ignore[assignment]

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

VISION_MAX_WIDTH = 256
HAND_ACTIVE_WINDOW_SECONDS = 2.0
HAND_IDLE_MIN_INTERVAL_SECONDS = 0.12
HAND_IDLE_FRAME_STRIDE = 2
DB_PERSIST_INTERVAL_ACTIVE_SECONDS = 0.5
DB_PERSIST_INTERVAL_NORMAL_SECONDS = 1.0


@dataclass
class _VisionObservation:
    present: bool
    posture_state: str
    posture_reason: str | None
    posture_quality: float
    attention_state: str
    attention_reason: str | None
    inference_ms: float
    observed_mono: float


def _should_rotate_180(device_id: str, policy: str) -> bool:
    mode = (policy or "esp32").strip().lower()
    if mode in ("all", "true", "1", "yes"):
        return True
    if mode in ("none", "false", "0", "no"):
        return False
    return (device_id or "").lower().startswith("esp32")


class _LegacySolutionsBackend:
    """MediaPipe <= 0.10.21 solutions.pose + solutions.hands backend."""

    name = "mediapipe.solutions"

    def __init__(self) -> None:
        self._pose = mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=0,
            smooth_landmarks=True,
            min_detection_confidence=0.45,
            min_tracking_confidence=0.45,
        )
        self._hands = mp.solutions.hands.Hands(
            static_image_mode=False,
            max_num_hands=2,
            model_complexity=0,
            min_detection_confidence=0.45,
            min_tracking_confidence=0.45,
        )

    def detect_pose(self, rgb: np.ndarray, _ts_ms: int):
        res = self._pose.process(rgb)
        return res.pose_landmarks.landmark if res and res.pose_landmarks else None

    def detect_hands(self, rgb: np.ndarray, _ts_ms: int) -> list:
        res = self._hands.process(rgb)
        if res and res.multi_hand_landmarks:
            return [h.landmark for h in res.multi_hand_landmarks]
        return []

    def close(self) -> None:
        try:
            self._pose.close()
        except Exception:
            pass
        try:
            self._hands.close()
        except Exception:
            pass


class _TasksLandmarkerBackend:
    """MediaPipe >= 0.10.30 / 1.x Tasks API PoseLandmarker + HandLandmarker backend."""

    name = "mediapipe.tasks"

    def __init__(self, pose_model_path: str | None, hand_model_path: str | None) -> None:
        vision = mp.tasks.vision
        base_opts_cls = mp.tasks.BaseOptions
        self._pose = None
        self._hands = None

        if pose_model_path:
            pose_opts = vision.PoseLandmarkerOptions(
                base_options=base_opts_cls(model_asset_path=pose_model_path),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=1,
                min_pose_detection_confidence=0.45,
                min_pose_presence_confidence=0.45,
                min_tracking_confidence=0.45,
            )
            self._pose = vision.PoseLandmarker.create_from_options(pose_opts)

        if hand_model_path:
            hand_opts = vision.HandLandmarkerOptions(
                base_options=base_opts_cls(model_asset_path=hand_model_path),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=2,
                min_hand_detection_confidence=0.45,
                min_hand_presence_confidence=0.45,
                min_tracking_confidence=0.45,
            )
            self._hands = vision.HandLandmarker.create_from_options(hand_opts)

    def detect_pose(self, rgb: np.ndarray, ts_ms: int):
        if self._pose is None:
            return None
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self._pose.detect_for_video(mp_img, ts_ms)
        if res and res.pose_landmarks:
            return res.pose_landmarks[0]
        return None

    def detect_hands(self, rgb: np.ndarray, ts_ms: int) -> list:
        if self._hands is None:
            return []
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self._hands.detect_for_video(mp_img, ts_ms)
        if res and res.hand_landmarks:
            return list(res.hand_landmarks)
        return []

    def close(self) -> None:
        if self._pose is not None:
            try:
                self._pose.close()
            except Exception:
                pass
        if self._hands is not None:
            try:
                self._hands.close()
            except Exception:
                pass


class _FallbackVisionBackend:
    """Graceful non-crashing fallback when MediaPipe solutions/models are unavailable."""

    name = "fallback.noop"

    def detect_pose(self, _rgb: np.ndarray, _ts_ms: int):
        return None

    def detect_hands(self, _rgb: np.ndarray, _ts_ms: int) -> list:
        return []

    def close(self) -> None:
        return None


def _create_vision_backend():
    """Select the fastest compatible MediaPipe backend without crashing on API changes."""
    if mp is not None and hasattr(mp, "solutions") and hasattr(mp.solutions, "pose") and hasattr(mp.solutions, "hands"):
        try:
            return _LegacySolutionsBackend()
        except Exception as exc:
            logger.warning("Failed to initialize MediaPipe solutions backend: %s", exc)

    if mp is not None and hasattr(mp, "tasks") and hasattr(mp.tasks, "vision"):
        backend_root = Path(__file__).resolve().parents[3]
        pose_candidates = [
            os.getenv("LUMOS_POSE_TASK_MODEL", ""),
            str(backend_root / "models" / "pose_landmarker_lite.task"),
            str(backend_root / "pose_landmarker_lite.task"),
        ]
        hand_candidates = [
            os.getenv("LUMOS_HAND_TASK_MODEL", ""),
            str(backend_root / "models" / "hand_landmarker.task"),
            str(backend_root / "hand_landmarker.task"),
        ]
        pose_path = next((p for p in pose_candidates if p and os.path.isfile(p)), None)
        hand_path = next((p for p in hand_candidates if p and os.path.isfile(p)), None)
        if pose_path or hand_path:
            try:
                return _TasksLandmarkerBackend(pose_path, hand_path)
            except Exception as exc:
                logger.warning("Failed to initialize MediaPipe tasks backend: %s", exc)

    logger.warning(
        "MediaPipe solutions API unavailable (installed=%s) and no .task models found; "
        "running fallback backend. Install mediapipe==0.10.21 or provide "
        "backend/models/pose_landmarker_lite.task & hand_landmarker.task for landmark inference.",
        getattr(mp, "__version__", "missing") if mp is not None else "missing",
    )
    return _FallbackVisionBackend()


class VisionPipeline:
    """Runs Pose/Hands inference in a hot worker thread and syncs DB/WS asynchronously."""

    def __init__(self) -> None:
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._sync_thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._last_broadcast_mono: float = 0.0
        self._inference_device: str = "cpu"

        self._sync_lock = threading.Lock()
        self._sync_event = threading.Event()
        self._pending_obs: _VisionObservation | None = None
        self._pending_gestures: deque[str] = deque(maxlen=16)
        self._last_db_ms: float = 0.0
        self._last_ws_ms: float = 0.0

    def start(self, loop: asyncio.AbstractEventLoop, inference_device: str = "cpu") -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._loop = loop
        self._inference_device = inference_device
        self._stop_event.clear()
        self._sync_event.clear()
        self._sync_thread = threading.Thread(
            target=self._sync_loop, name="lumos-vision-sync", daemon=True
        )
        self._sync_thread.start()
        self._thread = threading.Thread(target=self._run_loop, name="lumos-vision", daemon=True)
        self._thread.start()
        logger.info(
            "VisionPipeline background worker started (device=%s)",
            self._inference_device,
        )

    def stop(self) -> None:
        self._stop_event.set()
        camera_ingestion.notify_shutdown()
        self._sync_event.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        if self._sync_thread is not None:
            self._sync_thread.join(timeout=3.0)
            self._sync_thread = None
        logger.info("VisionPipeline background worker stopped")

    def _emit_ws(self, event_type: str, payload: dict, channels: list[str] | None = None) -> None:
        if self._loop is None or self._loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(
                ws_manager.broadcast(event_type, payload, channels=channels),
                self._loop,
            )
        except RuntimeError:
            pass

    def _enqueue_sync(self, obs: _VisionObservation, gesture_name: str | None) -> None:
        with self._sync_lock:
            self._pending_obs = obs
            if gesture_name is not None:
                self._pending_gestures.append(gesture_name)
        self._sync_event.set()

    def _sync_loop(self) -> None:
        """Persist observations to SQLite and broadcast WS snapshots off the inference thread."""
        last_persisted_key: tuple[bool, str, str | None, str, str | None] | None = None
        last_persist_mono = 0.0
        last_timer_tick = time.monotonic()

        while not self._stop_event.is_set():
            self._sync_event.wait(timeout=0.5)
            self._sync_event.clear()
            if self._stop_event.is_set():
                break

            with self._sync_lock:
                obs = self._pending_obs
                self._pending_obs = None
                gestures = list(self._pending_gestures)
                self._pending_gestures.clear()

            now_mono = time.monotonic()

            if obs is None and not gestures:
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

            obs_key = (
                (
                    obs.present,
                    obs.posture_state,
                    obs.posture_reason,
                    obs.attention_state,
                    obs.attention_reason,
                )
                if obs is not None
                else None
            )
            persist_interval = (
                DB_PERSIST_INTERVAL_ACTIVE_SECONDS
                if session_engine.get_mode() != "normal"
                else DB_PERSIST_INTERVAL_NORMAL_SECONDS
            )
            need_db_persist = bool(gestures) or (
                obs is not None
                and (
                    obs_key != last_persisted_key
                    or (now_mono - last_persist_mono) >= persist_interval
                )
            )

            if not need_db_persist:
                if obs is not None:
                    session_engine.latest_inference_ms = round(obs.inference_ms, 2)
                continue

            try:
                t_db0 = time.perf_counter()
                ws_ms = 0.0
                with SessionLocal() as db:
                    flags = {"mode_changed": False, "focus_changed": False}
                    if obs is not None:
                        flags = session_engine.process_vision_observation(
                            db=db,
                            present=obs.present,
                            posture_state=obs.posture_state,
                            posture_reason=obs.posture_reason,
                            posture_quality=obs.posture_quality,
                            attention_state=obs.attention_state,
                            attention_reason=obs.attention_reason,
                            inference_ms=obs.inference_ms,
                        )
                        last_persisted_key = obs_key
                        last_persist_mono = now_mono

                    for g_name in gestures:
                        self._handle_gesture(db, g_name)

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

                self._last_db_ms = db_ms
                self._last_ws_ms = ws_ms
            except Exception as exc:
                logger.warning("Vision state sync error (recovered): %s", exc)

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

        backend = _create_vision_backend()
        logger.info("VisionPipeline inference backend: %s", backend.name)
        rotate_policy = getattr(settings, "camera_rotate_180", "esp32")

        frame_counter = 0
        last_hand_seen_mono = -1e9
        last_hand_run_mono = -1e9
        last_ts_ms = 0

        def _timed_pose(img_rgb: np.ndarray, ts_ms: int):
            t0 = time.perf_counter()
            lm = backend.detect_pose(img_rgb, ts_ms)
            return lm, (time.perf_counter() - t0) * 1000.0

        def _timed_hands(img_rgb: np.ndarray, ts_ms: int):
            t0 = time.perf_counter()
            hands = backend.detect_hands(img_rgb, ts_ms)
            return hands, (time.perf_counter() - t0) * 1000.0

        pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lumos-mp")
        try:
            while not self._stop_event.is_set():
                packet = camera_ingestion.pop_next(timeout=0.25)
                if packet is None:
                    continue

                now_mono = time.monotonic()
                try:
                    t_frame_start = time.perf_counter()
                    frame_age_ms = max(0.0, (now_mono - packet.received_monotonic) * 1000.0)

                    t_dec0 = time.perf_counter()
                    arr = np.frombuffer(packet.jpeg_bytes, dtype=np.uint8)
                    frame_bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    decode_ms = (time.perf_counter() - t_dec0) * 1000.0

                    if frame_bgr is None:
                        logger.warning(
                            "Corrupted JPEG skipped seq=%s device=%s",
                            packet.sequence,
                            packet.device_id,
                        )
                        continue

                    if _should_rotate_180(packet.device_id, rotate_policy):
                        frame_bgr = cv2.rotate(frame_bgr, cv2.ROTATE_180)

                    t_res0 = time.perf_counter()
                    h, w = frame_bgr.shape[:2]
                    if w > VISION_MAX_WIDTH:
                        new_h = max(1, int(h * (VISION_MAX_WIDTH / float(w))))
                        frame_bgr = cv2.resize(
                            frame_bgr, (VISION_MAX_WIDTH, new_h), interpolation=cv2.INTER_LINEAR
                        )
                    resize_ms = (time.perf_counter() - t_res0) * 1000.0

                    t_col0 = time.perf_counter()
                    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                    rgb.flags.writeable = False
                    color_ms = (time.perf_counter() - t_col0) * 1000.0

                    frame_counter += 1
                    ts_ms = max(last_ts_ms + 1, int(now_mono * 1000.0))
                    last_ts_ms = ts_ms

                    hands_active = (now_mono - last_hand_seen_mono) < HAND_ACTIVE_WINDOW_SECONDS
                    run_hands = (
                        hands_active
                        or (frame_counter % HAND_IDLE_FRAME_STRIDE == 0)
                        or (now_mono - last_hand_run_mono) >= HAND_IDLE_MIN_INTERVAL_SECONDS
                    )

                    t_inf0 = time.perf_counter()
                    if run_hands:
                        last_hand_run_mono = now_mono
                        pose_fut = pool.submit(_timed_pose, rgb, ts_ms)
                        hand_fut = pool.submit(_timed_hands, rgb, ts_ms)
                        wait_futures((pose_fut, hand_fut))
                        landmarks, pose_ms = pose_fut.result()
                        all_hands, hands_ms = hand_fut.result()
                    else:
                        landmarks, pose_ms = _timed_pose(rgb, ts_ms)
                        all_hands = []
                        hands_ms = 0.0
                    parallel_infer_ms = (time.perf_counter() - t_inf0) * 1000.0

                    person_detected = landmarks is not None
                    pres = presence_det.update(person_detected, now_mono=now_mono)
                    pos = posture_det.evaluate_landmarks(landmarks, now_mono=now_mono)

                    if session_engine.is_attention_enabled():
                        att = attention_det.evaluate_landmarks(landmarks)
                    else:
                        att = attention_det.reset_off()

                    gesture = None
                    if run_hands:
                        if all_hands:
                            last_hand_seen_mono = now_mono
                        gesture = gesture_det.update_hands(all_hands, now_mono=now_mono)

                    inference_ms = resize_ms + color_ms + parallel_infer_ms

                    self._enqueue_sync(
                        _VisionObservation(
                            present=pres.present,
                            posture_state=pos.state,
                            posture_reason=pos.reason,
                            posture_quality=pos.quality,
                            attention_state=att.state,
                            attention_reason=att.reason,
                            inference_ms=inference_ms,
                            observed_mono=now_mono,
                        ),
                        gesture.name if gesture is not None else None,
                    )

                    total_ms = frame_age_ms + ((time.perf_counter() - t_frame_start) * 1000.0)
                    camera_ingestion.record_processing_metrics(
                        frame_age_ms=frame_age_ms,
                        decode_ms=decode_ms,
                        resize_ms=resize_ms,
                        color_ms=color_ms,
                        pose_ms=pose_ms,
                        hands_ms=hands_ms,
                        db_ms=self._last_db_ms,
                        ws_ms=self._last_ws_ms,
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
            pool.shutdown(wait=True, cancel_futures=True)
            backend.close()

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
