"""Learn which index poses are suitable for short-term image tracking."""
from __future__ import annotations

from math import cos, dist, isfinite, radians
from typing import Sequence

Point = tuple[float, ...]
Features = tuple[float, float, float]

# Wrist, index MCP/PIP/DIP/tip, middle MCP, pinky MCP. These are the relevant
# joints from AI Finger Counter's OPEN, PEACE, OTHER_PALM and FIST test poses.
# Only skeleton measurements, no photos or dependency on the original project.
JOINTS = (0, 5, 6, 7, 8, 9, 17)
EXAMPLES = (
    (True, ((0, 0), (-138, -182), (-188, -253), (-218, -301), (-240, -344), (-88, -210), (23, -197))),
    (True, ((0, 0), (-89, -210), (-111, -297), (-126, -359), (-139, -401), (-31, -214), (60, -159))),
    (True, ((0, 0), (95, -193), (128, -276), (147, -329), (160, -378), (36, -215), (-69, -177))),
    (False, ((0, 0), (-89, -210), (-92, -225), (-83, -158), (-72, -94), (-31, -214), (60, -159))),
)


def features(points: Sequence[Point]) -> Features | None:
    """Scale- and rotation-invariant straightness, wrist extension and palm reach."""
    wrist, base, pip, dip, tip, middle, pinky = points
    palm = max(dist(wrist, middle), dist(base, pinky))
    bones = dist(base, pip), dist(pip, dip), dist(dip, tip)
    wrist_pip = dist(wrist, pip)
    if min(palm, wrist_pip, *bones) < 1e-8:
        return None
    reach = dist(base, tip)
    values = reach / sum(bones), dist(wrist, tip) / wrist_pip, reach / palm
    return values if all(isfinite(x) for x in values) else None


def _straight(a: Point, b: Point, c: Point, degrees: float) -> bool:
    """Joint angle test via the cosine rule."""
    ab, bc = dist(a, b), dist(b, c)
    return dist(a, c) ** 2 > ab * ab + bc * bc - 2 * ab * bc * cos(radians(degrees))


def _teacher(points: Sequence[Point], values: Features) -> bool:
    """Use the finger counter's strict 160°/150° rule for calibration labels."""
    _, base, pip, dip, tip, _, _ = points
    return values[1] > 1.1 and _straight(base, pip, dip, 160) and _straight(pip, dip, tip, 150)


class IndexPoseModel:
    """Two-class nearest-centroid model. Fresh MediaPipe tips always take priority."""

    def __init__(self, profile=None) -> None:
        self.centers: dict[bool, Features] = {}
        self.counts = {False: 0, True: 0}
        self.calibration_samples = 0
        for label, pose in EXAMPLES:
            sample = features(pose)
            assert sample is not None
            self._fit(label, sample)
        if profile is not None:
            self.centers = {True: profile.pointing, False: profile.folded}
            # Preserve the guided model while allowing small warmup adjustments.
            self.counts = {True: 480, False: 6}

    def _fit(self, label: bool, sample: Features) -> None:
        self.counts[label] += 1
        old = self.centers.get(label, sample)
        n = self.counts[label]
        self.centers[label] = tuple(a + (b - a) / n for a, b in zip(old, sample))

    def extended(self, image: Sequence[Point], world: Sequence[Point],
                 *, calibrating: bool = False) -> bool:
        """Prefer 3D joints and recover from noisy depth using pixel-space reach."""
        wrist, base, pip, _, tip, middle, pinky = image
        palm = max(dist(wrist, middle), dist(base, pinky))
        area = abs((base[0] - wrist[0]) * (pinky[1] - wrist[1])
                   - (base[1] - wrist[1]) * (pinky[0] - wrist[0]))
        projected = (area >= 0.25 * palm**2 and dist(base, tip) >= 0.55 * palm
                     and dist(pip, tip) >= 0.28 * palm)
        for points in (world, image if projected else ()):
            if not points:
                continue
            sample = features(points)
            if sample is None:
                continue
            if calibrating and _teacher(points, sample):
                self._fit(True, sample)
                self.calibration_samples += 1
                return True
            if dist(sample, self.centers[True]) < dist(sample, self.centers[False]):
                return True
        return False
