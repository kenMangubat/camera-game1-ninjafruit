"""Thread 2: MediaPipe HandLandmarker (RunningMode.VIDEO) worker into LatestLandmarksSlot. See ARCHITECTURE.md 5. (Task 1)"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
import logging
from pathlib import Path
import threading
import time

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from src import config
from src.vision.camera_thread import FrameSnapshot, LatestFrameSlot
from src.vision.distance import palm_span
from src.vision.hand_follow import HandWindow
from src.vision.index_pose import Axis, Features, plausible_tip
from src.vision.pointing import DetectorLight, IndexLocator, TipCheck, UprightView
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
    index_axis: Axis | None = None
    tip_blocked: bool = False
    preview_norm: tuple[float, float] | None = None
    rechecked: bool = False
    low_light: bool = False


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
        self._verifier = None
        self._next_check_ns = 0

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

    def _create_landmarker(self, num_hands: int, *, still: bool = False) -> mp_vision.HandLandmarker:
        if not self._model_path.exists():
            raise FileNotFoundError(
                f"HandLandmarker model not found at {self._model_path}. "
                "Run 'scripts/setup_assets.py' first."
            )
        options = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=str(self._model_path)),
            running_mode=mp_vision.RunningMode.IMAGE if still else mp_vision.RunningMode.VIDEO,
            num_hands=num_hands,
            min_hand_detection_confidence=config.MP_MIN_DETECTION_CONF,
            min_hand_presence_confidence=config.MP_MIN_PRESENCE_CONF,
            min_tracking_confidence=config.MP_MIN_TRACKING_CONF,
        )
        return mp_vision.HandLandmarker.create_from_options(options)

    def _second_look(self, frame: FrameSnapshot, hand, locator: IndexLocator, check: TipCheck):
        """Run an independent still-image pass without moving the video tracker's crop."""
        if (not check.retry or frame.timestamp_ns < self._next_check_ns
                or time.perf_counter_ns() - frame.timestamp_ns >= config.FOLLOW_RETRY_NS):
            return None
        view = UprightView.around(hand, frame.width, frame.height)
        if view is None:
            return None
        self._next_check_ns = frame.timestamp_ns + (80_000_000 if check.suspect else 300_000_000)
        try:
            if self._verifier is None:
                self._verifier = self._create_landmarker(1, still=True)
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=view.picture(frame.rgb_frame))
            result = self._verifier.detect(image)
        except (RuntimeError, ValueError, OSError) as exc:
            logging.warning("Skipping fingertip verification: %s", exc)
            self._next_check_ns = frame.timestamp_ns + 5_000_000_000
            return None
        if not result.hand_landmarks:
            return None
        other = result.hand_landmarks[0]
        world = result.hand_world_landmarks[0] if result.hand_world_landmarks else ()
        view.restore(other, world, frame.width, frame.height)
        if not view.agrees(hand, other, frame.width, frame.height):
            return None
        confirmed = locator.check(other, world, frame.width, frame.height, frame.timestamp_ns)
        if not confirmed.suspect and confirmed.axis is not None:
            # A persistently sideways hand may need the same correction on the
            # very next frame. Only throttle unsuccessful attempts.
            self._next_check_ns = 0
            return other, world, confirmed
        return None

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
        locator = IndexLocator()
        light = DetectorLight()
        fps_window_start = time.perf_counter()
        fps_frames = 0

        try:
            while not self._stop_event.is_set():
                desired_hands = self.max_hands
                with self._meta_lock:
                    profile = self._profile
                if profile is not recovery.profile:
                    recovery = SwipeRecovery(profile)
                    locator = IndexLocator()
                if desired_hands != active_hands:
                    try:
                        landmarker.close()
                    except Exception:
                        pass
                    active_hands = desired_hands
                    recovery = SwipeRecovery(profile)
                    window.reset()
                    locator = IndexLocator()
                    landmarker = self._create_landmarker(active_hands)

                frame = self._frame_slot.wait_for_new(last_frame_seq, timeout=0.1)
                if frame is None:
                    continue
                last_frame_seq = frame.seq_id

                source_frame = frame
                enhanced = light.apply(frame.rgb_frame)
                if light.level:
                    frame = replace(frame, rgb_frame=enhanced)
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
                        and self._frame_slot.get() is source_frame
                        and time.perf_counter_ns() - frame.timestamp_ns < config.FOLLOW_RETRY_NS):
                    picture, box = window.close_up(frame.rgb_frame)
                    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=picture)
                    self._last_timestamp_ms += 1
                    result = landmarker.detect_for_video(mp_image, self._last_timestamp_ms)
                tips: list[tuple[float, float]] = []
                recovered = pose = palm_size = axis = preview = None
                blocked = rechecked = False
                if active_hands == 1 and result.hand_landmarks:
                    hand = result.hand_landmarks[0]
                    world = result.hand_world_landmarks[0] if result.hand_world_landmarks else ()
                    window.to_frame(hand, box, frame.width, frame.height)
                    check = locator.check(hand, world, frame.width, frame.height, frame.timestamp_ns)
                    verified = None
                    if check.retry and self._frame_slot.get() is source_frame:
                        verified = self._second_look(frame, hand, locator, check)
                    if verified:
                        hand, world, check = verified
                        rechecked = True
                    if check.suspect:
                        window.missed()
                        blocked, preview = True, check.preview
                        recovery.discard_anchor()
                    else:
                        window.measured(frame.rgb_frame, hand, box, frame.timestamp_ns)
                        locator.remember(hand, frame.width, frame.height, frame.timestamp_ns, check)
                        axis = check.axis
                        tip = hand[config.INDEX_FINGER_TIP_ID]
                        tips.append((float(tip.x), float(tip.y)))
                        palm_size = palm_span(hand, frame.width, frame.height)
                        pose = recovery.observe(frame, hand, world, self._calibrating.is_set())
                elif active_hands == 1:
                    window.missed()
                    recovered = recovery.locate(frame)
                else:
                    for hand in result.hand_landmarks:
                        if plausible_tip(hand, frame.width, frame.height):
                            tip = hand[config.INDEX_FINGER_TIP_ID]
                            tips.append((float(tip.x), float(tip.y)))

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
                        index_axis=axis, tip_blocked=blocked, preview_norm=preview,
                        rechecked=rechecked, low_light=bool(light.level),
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
            for detector in (self._verifier, landmarker):
                if detector is None:
                    continue
                try:
                    detector.close()
                except Exception:
                    pass
            self._set_fps(0.0)
