"""Check the index tip against the hand before it can drive the blade."""
from __future__ import annotations

from dataclasses import dataclass
from math import dist, hypot

import cv2
import numpy as np

from src.vision.index_pose import Axis, JOINTS, index_axis, joint_positions, plausible_tip


class DetectorLight:
    """Lift shadows in dark camera frames without changing the AR backdrop."""

    def __init__(self):
        # Quantized curves keep the work per frame to a thumbnail and one LUT.
        levels = np.arange(256, dtype=np.float32) / 255
        self.tables = [np.rint(255 * levels ** (1 - .05*i)).astype(np.uint8) for i in range(9)]
        self.level = 0
        self._exposure = None

    def apply(self, rgb: np.ndarray) -> np.ndarray:
        small = cv2.resize(rgb, (48, 32), interpolation=cv2.INTER_AREA)
        light = cv2.mean(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY))[0]
        # Smooth small changes to avoid alternating brightness as the hand moves.
        if self._exposure is None or abs(light - self._exposure) > 50:
            self._exposure = light
        else:
            self._exposure += .18 * (light - self._exposure)
        self.level = min(8, max(0, round((88 - self._exposure) / 8)))
        return cv2.LUT(rgb, self.tables[self.level]) if self.level else rgb


@dataclass(frozen=True)
class TipCheck:
    axis: Axis | None
    suspect: bool
    retry: bool
    preview: tuple[float, float] | None = None


class IndexLocator:
    """Use depth to distinguish pointing at the lens from a misplaced tip."""

    def __init__(self):
        self._last = None
        self._stamp = 0

    def check(self, hand, world, width: int, height: int, stamp: int) -> TipCheck:
        if not plausible_tip(hand, width, height):
            return TipCheck(None, True, False)
        image, xyz = joint_positions(hand, world, width, height)
        axis = index_axis(image, xyz)
        wrist, base, pip, dip, tip, middle, pinky = image
        palm = max(dist(wrist, middle), dist(base, pinky), dist(wrist, base))
        if palm < 5 or not (0 <= tip[0] < width and 0 <= tip[1] < height):
            return TipCheck(None, True, False)

        # A short projected finger is expected for a strong depth component.
        # Never extrapolate a 2D length onto a finger aimed at the lens.
        if axis and abs(axis[2]) > .65:
            return TipCheck(axis, False, False)

        mid, last = dist(pip, dip), dist(dip, tip)
        exposed = (mid > .12 * palm and dist(base, dip) > .36 * palm
                   and dist(base, dip) > .9 * (dist(base, pip) + mid))
        # With the two proximal bones in line, the last bone cannot double
        # all the way back to the knuckle. Do not apply that rule to a fist.
        collapsed = exposed and (last < .23 * mid or
                                 (last > 1.1 * mid and dist(base, tip) < .4 * dist(base, dip)))
        # Estimate the projected tip from independent palm and index joints.
        # World coordinates have a different scale, but share the camera axes.
        mismatch = False
        if xyz and axis:
            world_palm = max(dist(xyz[a][:2], xyz[b][:2]) for a, b in ((0, 5), (1, 6), (0, 1)))
            if world_palm > 1e-6:
                projected = tuple(base[i] + (xyz[4][i]-xyz[1][i])*palm/world_palm for i in (0, 1))
                mismatch = (dist(tip, projected) > .42*palm
                            and dist(tip, base) < .65*dist(projected, base))
        if axis is None and xyz and dist(base, tip) > .65*palm:
            axis = index_axis(image, ())

        preview = None
        jumped = False
        if self._last is not None and 0 < stamp - self._stamp <= 120_000_000:
            prior, frame_size = self._last
            if frame_size == (width, height):
                # Compare in DIP-local coordinates. A whole-hand swipe is fine,
                # a jump of the tip alone back onto a knuckle is suspicious.
                expected = tuple(dip[i] + prior[4][i] - prior[3][i] for i in (0, 1))
                stable = all(dist(tuple(old[i] + dip[i] - prior[3][i] for i in (0, 1)), new)
                             <= .16*palm for old, new in zip(prior[1:3], (base, pip)))
                if stable and dist(dip, prior[3]) <= 1.2*palm:
                    jumped = (dist(tip, expected) > .36*palm and dist(tip, base) < .5*dist(expected, base))
                    if 0 <= expected[0] < width and 0 <= expected[1] < height:
                        preview = expected[0]/width, expected[1]/height
        suspect = collapsed or mismatch or jumped
        # A fist must remain measurable for training. Occasionally look again
        # when a folded reading could also be a finger hidden against the palm.
        retry = suspect or (axis is None and dist(base, tip) < .52*palm)
        return TipCheck(axis, suspect, retry, preview if suspect else None)

    def remember(self, hand, width: int, height: int, stamp: int, check: TipCheck) -> None:
        if check.axis is None:
            self._last = None
            return
        pixels = [(hand[i].x * width, hand[i].y * height) for i in JOINTS]
        self._last = pixels, (width, height)
        self._stamp = stamp


@dataclass(frozen=True)
class UprightView:
    """Second look at a difficult pose with the index oriented upward."""
    matrix: np.ndarray
    side: int
    palm: float

    @classmethod
    def around(cls, hand, width: int, height: int) -> UprightView | None:
        if not plausible_tip(hand, width, height):
            return None
        points = np.array([(p.x*width, p.y*height) for p in hand], dtype=np.float32)
        if not np.isfinite(points).all():
            return None
        palm = max(dist(points[0], points[9]), dist(points[5], points[17]), dist(points[0], points[5]))
        if not 8 <= palm <= max(width, height):
            return None
        dx, dy = points[7] - points[5]
        if hypot(dx, dy) < .28*palm:
            dx, dy = points[9] - points[0]
        length = hypot(dx, dy)
        if length < 1:
            return None
        # Leave room beyond the DIP even when the first reading was too short.
        center = (points[0] + points[7]) / 2
        side = min(max(width, height), max(112, round(3.35*palm)))
        rotate = np.float64([[-dy, dx], [-dx, -dy]]) / length
        matrix = np.column_stack((rotate, side/2 - rotate @ center))
        return cls(matrix, side, palm)

    def picture(self, rgb: np.ndarray) -> np.ndarray:
        return cv2.warpAffine(rgb, self.matrix, (self.side, self.side),
                              flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def restore(self, hand, world, width: int, height: int) -> None:
        inverse = cv2.invertAffineTransform(self.matrix)
        for point in hand:
            x, y = inverse @ (point.x*self.side, point.y*self.side, 1.)
            point.x, point.y = float(x/width), float(y/height)
            if getattr(point, "z", None) is not None:
                point.z *= self.side/width
        for point in world:
            x, y = inverse[:, :2] @ (point.x, point.y)
            point.x, point.y = float(x), float(y)

    def agrees(self, original, retry, width: int, height: int) -> bool:
        # A new hand in the crop must never steal the cursor.
        return len(retry) == 21 and all(
            hypot((original[i].x-retry[i].x)*width, (original[i].y-retry[i].y)*height)
            < .42*self.palm for i in (0, 5, 9, 17))
