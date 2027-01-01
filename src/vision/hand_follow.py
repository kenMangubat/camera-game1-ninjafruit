"""Keep a fast hand inside MediaPipe's tracking crop with a window that follows it.

HandLandmarker looks for the hand where it was on the previous frame. During a
quick swipe the hand has already left that spot, and the full-frame palm
detector is unreliable on a small or blurred hand. We pass MediaPipe a view
that jumps with the hand, so the landmark model sees it in nearly the same
place every time. The view starts as the whole frame. If the hand is lost, it
narrows to a square around the expected position to search close up.
"""
from __future__ import annotations

import cv2
import numpy as np

from src import config

THUMB_WIDTH = 160
Box = tuple[int, int, int, int]  # left, top, width, height in frame pixels


class HandWindow:
    """Moving view of one hand. Landmarks are converted to frame space."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._box: Box | None = None  # view in which MediaPipe last found the hand
        self._center = (0.0, 0.0)
        self._hand = 0.0
        self._patch: np.ndarray | None = None
        self._patch_at = (0, 0)
        self._seen_ns = 0
        self._misses = 0
        self._shift = (0, 0)

    @property
    def active(self) -> bool:
        return self._box is not None

    @property
    def just_lost(self) -> bool:
        """True while the previous frame still had a measured hand."""
        return self.active and self._misses == 0

    @staticmethod
    def _thumbnail(rgb: np.ndarray) -> np.ndarray:
        height, width = rgb.shape[:2]
        size = THUMB_WIDTH, max(1, round(height * THUMB_WIDTH / width))
        return cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)

    def _jump(self, rgb: np.ndarray) -> tuple[int, int]:
        """Pixels the hand moved since it was last measured, or zero when unsure."""
        if self._patch is None:
            return 0, 0
        scores = cv2.matchTemplate(self._thumbnail(rgb), self._patch, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (x, y) = cv2.minMaxLoc(scores)
        left, top = self._patch_at
        if peak < config.FOLLOW_MIN_SCORE or peak - scores[top, left] < config.FOLLOW_MIN_GAIN:
            return 0, 0
        scale = rgb.shape[1] / THUMB_WIDTH
        dx, dy = round((x - left) * scale), round((y - top) * scale)
        # MediaPipe follows small movements more precisely without help.
        if max(abs(dx), abs(dy)) < config.FOLLOW_MIN_SHIFT * self._hand:
            return 0, 0
        return dx, dy

    def view(self, rgb: np.ndarray, timestamp_ns: int) -> tuple[np.ndarray, Box]:
        """Return the picture to analyse and the part of the frame it covers."""
        height, width = rgb.shape[:2]
        full = 0, 0, width, height
        if self.active and timestamp_ns - self._seen_ns > config.FOLLOW_TIMEOUT_S * 1e9:
            self.reset()
        self._shift = 0, 0
        # The hand may have reappeared elsewhere, so alternate with the full frame.
        if not self.active or self._misses % 2:
            return rgb, full
        self._shift = dx, dy = self._jump(rgb)
        if self._misses:
            return self.close_up(rgb)
        left, top, w, h = self._box
        return self._cut(rgb, (left + dx, top + dy, w, h))

    def close_up(self, rgb: np.ndarray) -> tuple[np.ndarray, Box]:
        """Search tightly around the hand's expected position after a miss."""
        side = max(96, round(config.FOLLOW_WINDOW * self._hand))
        x, y = (c + d for c, d in zip(self._center, self._shift))
        return self._cut(rgb, (round(x - side / 2), round(y - side / 2), side, side))

    @staticmethod
    def _cut(rgb: np.ndarray, box: Box) -> tuple[np.ndarray, Box]:
        left, top, width, height = box
        if box == (0, 0, rgb.shape[1], rgb.shape[0]):
            return rgb, box
        matrix = np.float32([[1, 0, -left], [0, 1, -top]])
        return cv2.warpAffine(rgb, matrix, (width, height), flags=cv2.INTER_NEAREST,
                              borderMode=cv2.BORDER_REPLICATE), box

    @staticmethod
    def to_frame(landmarks, box: Box, width: int, height: int) -> None:
        """Convert view coordinates to frame coordinates in place."""
        if box == (0, 0, width, height):
            return
        left, top, w, h = box
        for point in landmarks:
            point.x = (left + point.x * w) / width
            point.y = (top + point.y * h) / height
            if getattr(point, "z", None) is not None:
                point.z *= w / width

    def missed(self) -> None:
        """Note a frame without a hand."""
        self._misses += 1

    def measured(self, rgb: np.ndarray, landmarks, box: Box,
                 timestamp_ns: int) -> None:
        """Remember where a detected hand is and what it looks like."""
        height, width = rgb.shape[:2]
        xs, ys = [p.x * width for p in landmarks], [p.y * height for p in landmarks]
        hand = max(max(xs) - min(xs), max(ys) - min(ys))
        if not 8 <= hand <= 2 * max(width, height):
            self.reset()
            return
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self._center, self._hand = (cx, cy), hand
        self._seen_ns, self._misses = timestamp_ns, 0
        left, top, w, h = box
        if (w, h) != (width, height) and not 0.35 <= hand / w <= 0.92:
            # The hand no longer suits this close-up. Go back to the whole frame.
            left, top, w, h = 0, 0, width, height
        else:
            # Drift back to centre in small steps that MediaPipe tolerates.
            step = max(1, round(config.FOLLOW_RECENTER * hand))
            if (w, h) == (width, height):
                ex, ey = -left, -top
                slack = 0
            else:
                ex, ey, slack = cx - left - w / 2, cy - top - h / 2, 0.06 * w
            left += round(max(-step, min(step, ex))) if abs(ex) > slack else 0
            top += round(max(-step, min(step, ey))) if abs(ey) > slack else 0
        self._box = left, top, w, h

        thumb = self._thumbnail(rgb)
        rows, columns = thumb.shape[:2]
        scale = columns / width
        x0, x1 = max(0, int(min(xs) * scale) - 2), min(columns, int(max(xs) * scale) + 3)
        y0, y1 = max(0, int(min(ys) * scale) - 2), min(rows, int(max(ys) * scale) + 3)
        self._patch = None
        if x1 - x0 >= 8 and y1 - y0 >= 8 and thumb[y0:y1, x0:x1].std() >= 6:
            self._patch, self._patch_at = thumb[y0:y1, x0:x1].copy(), (x0, y0)
