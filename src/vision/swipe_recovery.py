"""Fingertip preview and independent motion evidence during detection gaps."""
from __future__ import annotations

from collections import deque
from math import dist

import cv2
import numpy as np

from src import config
from src.vision.camera_thread import FrameSnapshot
from src.vision.index_pose import Features, IndexPoseModel, joint_positions
from src.vision.personalization import FingerProfile


class SwipeRecovery:
    """Keep a real frame as an anchor. Never learn from a guessed location."""

    def __init__(self, profile: FingerProfile | None = None) -> None:
        self.profile = profile
        self.pose = IndexPoseModel(profile)
        self.anchor: FrameSnapshot | None = None
        self._calibrating = False
        self._motion: deque[np.ndarray] = deque(maxlen=20)
        self.confirmed_from_ns: int | None = None
        self._max_gap = min(0.65, 6.5 * profile.freshness_s) if profile else config.SWIPE_DISPLAY_GRACE_S

    def discard_anchor(self) -> None:
        """Do not confirm a crossing through a known unreliable tip."""
        self.anchor = None
        self.confirmed_from_ns = None
        self._motion.clear()

    @staticmethod
    def _thumbnail(frame: FrameSnapshot) -> np.ndarray:
        small = cv2.resize(frame.rgb_frame, (160, 120), interpolation=cv2.INTER_AREA)
        return cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)

    def _crossed(self, prev: FrameSnapshot, frame: FrameSnapshot, end: tuple[float, float]) -> bool:
        """Check that a moving foreground crossed the interior of a measured swipe."""
        if not self.profile or len(self._motion) < 2 or prev.rgb_frame.shape != frame.rgb_frame.shape:
            return False
        elapsed = (frame.timestamp_ns - prev.timestamp_ns) * 1e-9
        if not 0 < elapsed <= self._max_gap:
            return False
        scale = max(config.SCREEN_WIDTH / frame.width, config.SCREEN_HEIGHT / frame.height)
        travel = dist(self._tip, end) * scale
        if travel < max(225, elapsed * config.SWIPE_MIN_SPEED):
            return False
        before, after = self._thumbnail(prev), self._thumbnail(frame)
        # Require a transient shape distinct from BOTH endpoints. A hand that
        # vanishes and reappears elsewhere leaves the middle unchanged.
        positions = []
        for f in (0.30, 0.50, 0.70):
            x = round((self._tip[0] + f * (end[0]-self._tip[0])) * 160 / frame.width)
            y = round((self._tip[1] + f * (end[1]-self._tip[1])) * 120 / frame.height)
            if not (5 <= x < 155 and 5 <= y < 115):
                return False
            positions.append((x, y))
        hits = []
        for image in self._motion:
            changed = cv2.min(cv2.absdiff(before, image), cv2.absdiff(after, image)) > 24
            if changed.mean() > 0.20:
                continue  # camera movement or exposure change
            counts = [np.count_nonzero(changed[y-5:y+6, x-5:x+6]) for x, y in positions]
            if max(counts) >= 16:
                hits.append(int(np.argmax(counts)))
        return len(hits) >= 2 and max(hits[1:]) > hits[0]

    def observe(self, frame: FrameSnapshot, landmarks, world, calibrating: bool) -> Features | None:
        """Remember the finger patch only if the index appears extended."""
        previous, self.anchor = self.anchor, None
        self.confirmed_from_ns = None
        if calibrating and not self._calibrating:
            self.pose = IndexPoseModel(self.profile)
        self._calibrating = calibrating
        if len(landmarks) != 21:
            self._motion.clear()
            return
        xy, xyz = joint_positions(landmarks, world, frame.width, frame.height)
        sample, extended = self.pose.measure(xy, xyz, calibrating=calibrating)
        if extended:
            if previous and self._crossed(previous, frame, xy[4]):
                self.confirmed_from_ns = previous.timestamp_ns
            self.anchor = frame
            self._pip, self._dip, self._tip = xy[2:5]
        self._motion.clear()
        return sample

    def locate(self, frame: FrameSnapshot) -> tuple[float, float] | None:
        """Match the last visible finger across the frame, rejecting ambiguous peaks."""
        prev = self.anchor
        if prev is None:
            return None
        age = (frame.timestamp_ns - prev.timestamp_ns) * 1e-9
        if not 0 < age <= self._max_gap or prev.rgb_frame.shape != frame.rgb_frame.shape:
            self.anchor = None
            self._motion.clear()
            return None
        if self.profile:
            self._motion.append(self._thumbnail(frame))
        if age > config.SWIPE_DISPLAY_GRACE_S:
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
