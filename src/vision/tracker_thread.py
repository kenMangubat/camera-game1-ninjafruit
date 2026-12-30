"""Thread 2: MediaPipe HandLandmarker (RunningMode.VIDEO) worker into LatestLandmarksSlot. See ARCHITECTURE.md 5. (Task 1)"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import threading
import time

import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision as mp_vision

from src import config
from src.vision.camera_thread import LatestFrameSlot


@dataclass(frozen=True)
class LandmarksSnapshot:
    fingertips_norm: tuple[tuple[float, float], ...]
    det_seq: int
    frame_seq: int
    timestamp_ns: int
    frame_width: int
    frame_height: int


class LatestLandmarksSlot:
    """Thread-safe single-slot mailbox for the newest HandLandmarker detections."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshot: LandmarksSnapshot | None = None

    def put(self, snapshot: LandmarksSnapshot) -> None:
        with self._lock:
            self._snapshot = snapshot

    def get(self) -> LandmarksSnapshot | None:
        with self._lock:
            return self._snapshot


class HandTrackerThread(threading.Thread):
    """Daemon thread running MediaPipe HandLandmarker in VIDEO mode on newest camera frames."""

    def __init__(
        self,
        frame_slot: LatestFrameSlot,
        landmarks_slot: LatestLandmarksSlot,
        stop_event: threading.Event,
        model_path: Path = config.HAND_MODEL_PATH,
        num_hands: int = config.MP_SINGLE_HANDS,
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
        fps_window_start = time.perf_counter()
        fps_frames = 0

        try:
            while not self._stop_event.is_set():
                desired_hands = self.max_hands
                if desired_hands != active_hands:
                    try:
                        landmarker.close()
                    except Exception:
                        pass
                    active_hands = desired_hands
                    landmarker = self._create_landmarker(active_hands)

                frame = self._frame_slot.wait_for_new(last_frame_seq, timeout=0.1)
                if frame is None:
                    continue
                last_frame_seq = frame.seq_id

                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame.rgb_frame)
                now_ms = time.perf_counter_ns() // 1_000_000
                timestamp_ms = max(now_ms, self._last_timestamp_ms + 1)
                self._last_timestamp_ms = timestamp_ms

                result = landmarker.detect_for_video(mp_image, timestamp_ms)

                tips: list[tuple[float, float]] = []
                if result.hand_landmarks:
                    for hand_lms in result.hand_landmarks:
                        if len(hand_lms) > config.INDEX_FINGER_TIP_ID:
                            tip = hand_lms[config.INDEX_FINGER_TIP_ID]
                            tips.append((float(tip.x), float(tip.y)))

                self._det_seq += 1
                self._landmarks_slot.put(
                    LandmarksSnapshot(
                        fingertips_norm=tuple(tips),
                        det_seq=self._det_seq,
                        frame_seq=frame.seq_id,
                        timestamp_ns=time.perf_counter_ns(),
                        frame_width=frame.width,
                        frame_height=frame.height,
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
