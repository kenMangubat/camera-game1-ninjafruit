"""Relative palm scale and single-player smoothing for distant hands."""
from __future__ import annotations

from math import dist, hypot, isfinite, sqrt

# Logical pixels. A hold is replayed at each radius before discarding its path.
RADII = (10, 16, 22, 28, 34, 40)
FAR_RATIO = 0.85


def palm_span(hand, width: int, height: int) -> float | None:
    """Fraction of frame width occupied by the palm, independent of finger curl."""
    if len(hand) != 21 or min(width, height) <= 0:
        return None
    wrist, index, middle, pinky = [
        (hand[i].x, hand[i].y * height / width) for i in (0, 5, 9, 17)
    ]
    # Use several axes so rotating the palm edge-on need not look like a step back.
    spans = (dist(wrist, middle), dist(wrist, index), dist(wrist, pinky), dist(index, pinky))
    if not all(map(isfinite, spans)):
        return None
    size = max(spans)
    return size if 0.01 <= size <= 1.0 else None


def far_alpha(delta: float, radius: int, previous: tuple[float, float],
              movement: tuple[float, float]) -> float:
    """Release on a large move or two aligned steps, even on a fast camera."""
    a, b = hypot(*previous), hypot(*movement)
    if (min(a, b) >= max(3, .15 * radius)
            and previous[0]*movement[0] + previous[1]*movement[1] > .9*a*b):
        return 1.
    return .25 + .75 * min(1., max(0., delta / radius - 1.))


def replay_far(points) -> tuple[float, ...]:
    """RMS per-frame displacement, using the same filter as live play."""
    scores = []
    for radius in RADII:
        x, y = points[0][1]
        previous = (0., 0.)
        squared = 0.
        for (_, (px, py), _), (_, (rx, ry), _) in zip(points, points[1:]):
            delta = dist((x, y), (rx, ry))
            movement = rx-px, ry-py
            alpha = far_alpha(delta, radius, previous, movement)
            previous = movement
            x += (rx - x) * alpha
            y += (ry - y) * alpha
            squared += (delta * alpha)**2
        scores.append(round(sqrt(squared / (len(points) - 1)), 4))
    return tuple(scores)
