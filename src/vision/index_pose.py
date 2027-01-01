"""Learn which index poses are suitable for short-term image tracking."""
from __future__ import annotations

from math import cos, dist, hypot, isfinite, radians, sqrt
from typing import Sequence

Point = tuple[float, ...]
Features = tuple[float, float, float]

# Wrist, index MCP/PIP/DIP/tip, middle MCP, pinky MCP. These are the relevant
# joints from AI Finger Counter's OPEN, PEACE, OTHER_PALM and FIST test poses.
# Only skeleton measurements, no photos or dependency on the original project.
JOINTS = (0, 5, 6, 7, 8, 9, 17)
Axis = tuple[float, float, float]
_DIAG = sqrt(.5)
# The camera is already mirrored. Directions here match the player's screen.
AIMS: dict[str, Axis] = {
    "up": (0, -1, 0), "down": (0, 1, 0),
    "left": (-1, 0, 0), "right": (1, 0, 0),
    "up-left": (-_DIAG, -_DIAG, 0), "up-right": (_DIAG, -_DIAG, 0),
    "down-left": (-_DIAG, _DIAG, 0), "down-right": (_DIAG, _DIAG, 0),
    "toward camera": (0, 0, -1),
}


def matches_aim(axis: Axis | None, aim: str) -> bool:
    if axis is None:
        return False
    x, y, z = axis
    if aim == "toward camera":
        return z <= -.60
    dx, dy, _ = AIMS[aim]
    # Allow some depth while keeping the projected heading near the arrow.
    length = hypot(x, y)
    return length > 0 and abs(z) < .8 and x*dx + y*dy >= cos(radians(30)) * length


def joint_positions(hand, world, width: int, height: int):
    """Pixel coordinates and depth in consistent units for one hand."""
    image = [(hand[i].x * width, hand[i].y * height) for i in JOINTS]
    xyz = [(world[i].x, world[i].y, world[i].z) for i in JOINTS] if len(world) == 21 else []
    if any(v is None for p in xyz for v in p):
        xyz = []
    if not xyz or features(xyz) is None:
        # Image landmark depth uses the width of the inference view as its unit.
        xyz = [(x, y, (getattr(hand[i], "z", None) or 0.) * width) for i, (x, y) in zip(JOINTS, image)]
        if not any(p[2] for p in xyz) or features(xyz) is None:
            xyz = []
    return image, xyz


def index_axis(image: Sequence[Point], world: Sequence[Point]) -> Axis | None:
    """Unit direction from the index knuckle to the tip, including foreshortening."""
    points = world or image
    values = features(points)
    if values is None or values[0] < .84 or values[2] < .38:
        return None
    _, base, pip, dip, tip, _, _ = points
    if not _straight(base, pip, dip, 135) or not _straight(pip, dip, tip, 125):
        return None
    vector = tuple(b-a for a, b in zip(base, tip))
    length = hypot(*vector)
    return (vector[0]/length, vector[1]/length, vector[2]/length if len(vector) == 3 else 0.)


EXAMPLES = (
    (True, ((0, 0), (-138, -182), (-188, -253), (-218, -301), (-240, -344), (-88, -210), (23, -197))),
    (True, ((0, 0), (-89, -210), (-111, -297), (-126, -359), (-139, -401), (-31, -214), (60, -159))),
    (True, ((0, 0), (95, -193), (128, -276), (147, -329), (160, -378), (36, -215), (-69, -177))),
    (False, ((0, 0), (-89, -210), (-92, -225), (-83, -158), (-72, -94), (-31, -214), (60, -159))),
)


def plausible_tip(landmarks, width: int, height: int) -> bool:
    """Reject isolated fingertip jumps without assuming a palm orientation."""
    if len(landmarks) != 21:
        return False
    wrist, base, pip, dip, tip, middle, pinky = [
        (landmarks[i].x * width, landmarks[i].y * height) for i in JOINTS
    ]
    if not all(isfinite(v) for p in (wrist, base, pip, dip, tip, middle, pinky) for v in p):
        return False
    scale = max(dist(wrist, middle), dist(base, pinky), dist(wrist, base),
                dist(wrist, pinky), dist(base, pip))
    # A segment can appear very short when pointing at the camera.
    return scale > 0 and dist(dip, tip) <= 0.95 * scale and dist(pip, dip) <= scale


def features(points: Sequence[Point]) -> Features | None:
    """Scale- and rotation-invariant straightness, wrist extension and palm reach."""
    wrist, base, pip, dip, tip, middle, pinky = points
    palm = max(dist(wrist, middle), dist(base, pinky))
    bones = dist(base, pip), dist(pip, dip), dist(dip, tip)
    wrist_pip = dist(wrist, pip)
    if min(palm, *bones) < 1e-8 or max(bones) > 1.25 * palm:
        return None
    reach = dist(base, tip)
    extension = dist(wrist, tip) / max(wrist_pip, 1e-8)
    # A straight finger pointing sideways or back towards the wrist can have
    # very little wrist-to-tip extension. Unbend the knuckle only when BOTH
    # index joints are straight. Folded fingers keep their measured reach.
    if (reach > 0.42 * palm and _straight(base, pip, dip, 155)
            and _straight(pip, dip, tip, 145)):
        aligned = (palm + reach) / (palm + bones[0])
        if extension < 1.1 or extension > 1.8:
            extension = aligned
    elif wrist_pip < 1e-8:
        return None
    values = reach / sum(bones), extension, reach / palm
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
        return self.measure(image, world, calibrating=calibrating)[1]

    def measure(self, image: Sequence[Point], world: Sequence[Point],
                *, calibrating: bool = False) -> tuple[Features | None, bool]:
        """Prefer 3D joints and recover from noisy depth using pixel-space reach."""
        wrist, base, pip, _, tip, middle, pinky = image
        palm = max(dist(wrist, middle), dist(base, pinky))
        area = abs((base[0] - wrist[0]) * (pinky[1] - wrist[1])
                   - (base[1] - wrist[1]) * (pinky[0] - wrist[0]))
        depth = features(world) if world else None
        flat = features(image)
        edge_on = depth is None and flat is not None and _teacher(image, flat)
        projected = ((area >= 0.25 * palm**2 or edge_on) and dist(base, tip) >= 0.55 * palm
                     and dist(pip, tip) >= 0.28 * palm)
        for points, sample in ((world, depth), (image, flat if projected else None)):
            if sample is None:
                continue
            if calibrating and _teacher(points, sample):
                self._fit(True, sample)
                self.calibration_samples += 1
                return sample, True
            if dist(sample, self.centers[True]) < dist(sample, self.centers[False]):
                return sample, True
        return depth or flat, False
