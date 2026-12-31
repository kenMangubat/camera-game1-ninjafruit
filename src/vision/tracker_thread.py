"""Thread 2: MediaPipe HandLandmarker (RunningMode.VIDEO) worker into LatestLandmarksSlot. See ARCHITECTURE.md 5. (Task 1)"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path
import threading
import time

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from src import config
from src.vision.camera_thread import LatestFrameSlot
from src.vision.distance import palm_span
from src.vision.hand_follow import HandWindow
from src.vision.index_pose import Features, plausible_tip
from src.vision.personalization import FingerProfile
from src.vision.swipe_recovery import SwipeRecovery


@dataclass(frozen=True)
class LandmarksSnapshot:
    fingertips_norm: tuple[tuple[float, float], ...]
    det_seq: int
    frame_seq: int
    timestamp_ns: int
    frame_width: int
    frame_height: int
    recovery_norm: tuple[float, float] | None = None
    calibration_samples: int = 0
    pose_features: Features | None = None
    confirmed_from_ns: int | None = None
    palm_size: float | None = None


class LatestLandmarksSlot:
    """Keep the latest reading and a bounded motion history for fast gestures."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._history: deque[LandmarksSnapshot] = deque(maxlen=8)

    def put(self, snapshot: LandmarksSnapshot) -> None:
        with self._lock:
            self._history.append(snapshot)

    def get(self) -> LandmarksSnapshot | None:
        with self._lock:
            return self._history[-1] if self._history else None

    def since(self, sequence: int) -> list[LandmarksSnapshot]:
        """Drain recent positions together so a direction change survives a slow draw."""
        with self._lock:
            if not self._history or self._history[-1].det_seq <= sequence:
                return []
            cutoff = self._history[-1].timestamp_ns - int(config.SWIPE_RECOVERY_S * 1e9)
            return [s for s in self._history if s.det_seq > sequence and s.timestamp_ns >= cutoff]


class HandTrackerThread(threading.Thread):
    """Daemon thread running MediaPipe HandLandmarker in VIDEO mode on newest camera frames."""

    def __init__(
        self,
        frame_slot: LatestFrameSlot,
        landmarks_slot: LatestLandmarksSlot,
        stop_event: threading.Event,
        model_path: Path = config.HAND_MODEL_PATH,
        num_hands: int = config.MP_SINGLE_HANDS,
        profile: FingerProfile | None = None,
    ) -> None:
        super().__init__(name="HandTrackerThread", daemon=True)
        self._frame_slot = frame_slot
        self._landmarks_slot = landmarks_slot
        self._stop_event = stop_event
        self._model_path = Path(model_path)

        self._meta_lock = threading.Lock()
        self._desired_num_hands: int = max(1, int(num_hands))
        self._fps: float = 0.0
        self._error: str | None = None
        self._last_timestamp_ms: int = 0
        self._det_seq: int = 0
        self._calibrating = threading.Event()
        self._profile = profile

    def set_profile(self, profile: FingerProfile | None) -> None:
        with self._meta_lock:
            self._profile = profile

    def set_calibrating(self, enabled: bool) -> None:
        """Allow only the single-player warmup to fit the player's pose."""
        if enabled:
            self._calibrating.set()
        else:
            self._calibrating.clear()

    def set_max_hands(self, num_hands: int) -> None:
        """Dynamically switch between 1-hand fast crop-tracking (SP/Menu) and multi-hand (1v1)."""
        target = max(1, int(num_hands))
        with self._meta_lock:
            self._desired_num_hands = target

    @property
    def max_hands(self) -> int:
        with self._meta_lock:
            return self._desired_num_hands

    @property
    def fps(self) -> float:
        with self._meta_lock:
            return self._fps

    @property
    def error(self) -> str | None:
        with self._meta_lock:
            return self._error

    def _set_fps(self, fps: float) -> None:
        with self._meta_lock:
            self._fps = fps

    def _set_error(self, message: str | None) -> None:
        with self._meta_lock:
            self._error = message

    def _create_landmarker(self, num_hands: int) -> mp_vision.HandLandmarker:
        if not self._model_path.exists():
            raise FileNotFoundError(
                f"HandLandmarker model not found at {self._model_path}. "
                "Run 'scripts/setup_assets.py' first."
            )
        options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(self._model_path)),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=num_hands,
            min_hand_detection_confidence=config.MP_MIN_DETECTION_CONF,
            min_hand_presence_confidence=config.MP_MIN_PRESENCE_CONF,
            min_tracking_confidence=config.MP_MIN_TRACKING_CONF,
        )
        return mp_vision.HandLandmarker.create_from_options(options)

    def run(self) -> None:
        landmarker: mp_vision.HandLandmarker | None = None
        active_hands = self.max_hands
        try:
            landmarker = self._create_landmarker(active_hands)
        except Exception as exc:
            self._set_error(str(exc))
            return

        last_frame_seq = 0
        recovery = SwipeRecovery(self._profile)
        window = HandWindow()
        fps_window_start = time.perf_counter()
        fps_frames = 0

        try:
            while not self._stop_event.is_set():
                desired_hands = self.max_hands
                with self._meta_lock:
                    profile = self._profile
                if profile is not recovery.profile:
                    recovery = SwipeRecovery(profile)
                if desired_hands != active_hands:
                    try:
                        landmarker.close()
                    except Exception:
                        pass
                    active_hands = desired_hands
                    recovery = SwipeRecovery(profile)
                    window.reset()
                    landmarker = self._create_landmarker(active_hands)

                frame = self._frame_slot.wait_for_new(last_frame_seq, timeout=0.1)
                if frame is None:
                    continue
                last_frame_seq = frame.seq_id

                picture, box = frame.rgb_frame, (0, 0, frame.width, frame.height)
                if active_hands == 1:
                    picture, box = window.view(frame.rgb_frame, frame.timestamp_ns)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=picture)
                now_ms = frame.timestamp_ns // 1_000_000
                timestamp_ms = max(now_ms, self._last_timestamp_ms + 1)
                self._last_timestamp_ms = timestamp_ms

                result = landmarker.detect_for_video(mp_image, timestamp_ms)
                # The hand can still outrun the view. Search close up once on this
                # same frame, unless a newer frame is already waiting.
                if (active_hands == 1 and window.just_lost and not result.hand_landmarks
                        and self._frame_slot.get() is frame
                        and time.perf_counter_ns() - frame.timestamp_ns < config.FOLLOW_RETRY_NS):
                    picture, box = window.close_up(frame.rgb_frame)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=picture)
                    self._last_timestamp_ms += 1
                    result = landmarker.detect_for_video(mp_image, self._last_timestamp_ms)
                if active_hands == 1:
                    if result.hand_landmarks:
                        window.to_frame(result.hand_landmarks[0], box, frame.width, frame.height)
                        window.measured(frame.rgb_frame, result.hand_landmarks[0], box, frame.timestamp_ns)
                    else:
                        window.missed()

                tips: list[tuple[float, float]] = []
                if result.hand_landmarks:
                    for hand_lms in result.hand_landmarks:
                        if plausible_tip(hand_lms, frame.width, frame.height):
                            tip = hand_lms[config.INDEX_FINGER_TIP_ID]
                            tips.append((float(tip.x), float(tip.y)))

                recovered = None
                pose = None
                palm_size = None
                if active_hands == 1:
                    if tips:
                        worlds = result.hand_world_landmarks
                        palm_size = palm_span(result.hand_landmarks[0], frame.width, frame.height)
                        pose = recovery.observe(frame, result.hand_landmarks[0], worlds[0] if worlds else (),
                                                self._calibrating.is_set())
                    else:
                        recovered = recovery.locate(frame)

                self._det_seq += 1
                self._landmarks_slot.put(
                    LandmarksSnapshot(
                        fingertips_norm=tuple(tips),
                        det_seq=self._det_seq,
                        frame_seq=frame.seq_id,
                        timestamp_ns=frame.timestamp_ns,
                        frame_width=frame.width,
                        frame_height=frame.height,
                        recovery_norm=recovered,
                        calibration_samples=recovery.pose.calibration_samples,
                        pose_features=pose,
                        palm_size=palm_size,
                        confirmed_from_ns=recovery.confirmed_from_ns if tips else None,
                    )
                )

                fps_frames += 1
                now_s = time.perf_counter()
                elapsed = now_s - fps_window_start
                if elapsed >= 0.5:
                    self._set_fps(fps_frames / elapsed)
                    fps_frames = 0
                    fps_window_start = now_s
        except Exception as exc:
            self._set_error(str(exc))
        finally:
            if landmarker is not None:
                try:
                    landmarker.close()
                except Exception:
                    pass
            self._set_fps(0.0)
