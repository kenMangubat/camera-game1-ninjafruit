"""Visual-only index tracking during a short MediaPipe dropout."""
from __future__ import annotations

from math import dist

import cv2
import numpy as np

from src import config
from src.vision.camera_thread import FrameSnapshot
from src.vision.index_pose import IndexPoseModel, JOINTS


class SwipeRecovery:
    """Keep a real frame as an anchor. Never learn from a guessed location."""

    def __init__(self) -> None:
        self.pose = IndexPoseModel()
        self.anchor: FrameSnapshot | None = None
        self._calibrating = False

    def observe(self, frame: FrameSnapshot, landmarks, world, calibrating: bool) -> None:
        """Remember the finger patch only if the index appears extended."""
        self.anchor = None
        if calibrating and not self._calibrating:
            self.pose = IndexPoseModel()
        self._calibrating = calibrating
        if len(landmarks) != 21:
            return
        xy = [(landmarks[i].x * frame.width, landmarks[i].y * frame.height) for i in JOINTS]
        xyz = [(world[i].x, world[i].y, world[i].z) for i in JOINTS] if len(world) == 21 else []
        if self.pose.extended(xy, xyz, calibrating=calibrating):
            self.anchor = frame
            self._pip, self._dip, self._tip = xy[2:5]

    def locate(self, frame: FrameSnapshot) -> tuple[float, float] | None:
        """Match the last visible finger across the frame, rejecting ambiguous peaks."""
        prev = self.anchor
        if prev is None:
            return None
        age = (frame.timestamp_ns - prev.timestamp_ns) * 1e-9
        if not 0 < age <= config.SWIPE_DISPLAY_GRACE_S or prev.rgb_frame.shape != frame.rgb_frame.shape:
            self.anchor = None
            return None

        # A small search image supports large jumps without computing dense flow.
        scale = min(1.0, 384 / frame.width)
        size = round(frame.width * scale), round(frame.height * scale)
        radius = max(6, min(18, round(dist(self._pip, self._tip) * scale * 0.46)))
        # Include the fingertip silhouette. A patch around the DIP alone can
        # match several places along the same extended finger.
        cx, cy = (round((0.75 * tip + 0.25 * dip) * scale)
                  for tip, dip in zip(self._tip, self._dip))
        x, y = cx - radius, cy - radius
        if x < 0 or y < 0 or cx + radius > size[0] or cy + radius > size[1]:
            return None

        def gray(snapshot: FrameSnapshot) -> np.ndarray:
            small = cv2.resize(snapshot.rgb_frame, size, interpolation=cv2.INTER_LINEAR)
            return cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)

        patch = gray(prev)[y:cy + radius, x:cx + radius]
        if patch.std() < 9:
            return None
        scores = cv2.matchTemplate(gray(frame), patch, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (mx, my) = cv2.minMaxLoc(scores)
        if peak < config.SWIPE_TEMPLATE_MIN_SCORE:
            return None
        scores[max(0, my-radius):my+radius+1, max(0, mx-radius):mx+radius+1] = -1
        if peak - scores.max() < config.SWIPE_TEMPLATE_MIN_MARGIN:
            return None
        u = (self._tip[0] + (mx - x) / scale) / frame.width
        v = (self._tip[1] + (my - y) / scale) / frame.height
        return (u, v) if 0 <= u <= 1 and 0 <= v <= 1 else None
