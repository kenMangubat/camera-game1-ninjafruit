"""Continuous fingertip collisions with linearly moving circles."""

from collections.abc import Iterable
from math import atan2
from typing import NamedTuple, Protocol

from src import config

Point = tuple[float, float]


class CircleTarget(Protocol):
    prev_pos: Point
    pos: Point
    radius: float
    sliced: bool


class SwipeHit(NamedTuple):
    target: CircleTarget
    t: float
    cut_angle_rad: float
    closest_pt: Point


def swept_segment_circle(
    seg_start: Point,
    seg_end: Point,
    center_prev: Point,
    center_curr: Point,
    radius: float,
    blade_radius: float = config.BLADE_RADIUS,
) -> tuple[bool, float, float, Point]:
    """Return overlap, closest-approach time, screen angle and closest point.

    The point is in the circle's final frame. Swipe eligibility is handled
    separately by resolve_swipe_hits.
    """
    ax, ay = seg_start
    bx, by = seg_end
    cx, cy = center_curr
    # Translate the start so the target stays at its final center throughout.
    start_x = ax + (cx - center_prev[0])
    start_y = ay + (cy - center_prev[1])
    dx, dy = bx - start_x, by - start_y
    length_sq = dx * dx + dy * dy
    if length_sq < 1e-6:
        t = 1.0
        qx, qy = bx, by
    else:
        projection = ((cx - start_x) * dx + (cy - start_y) * dy) / length_sq
        t = min(1.0, max(0.0, projection))
        qx, qy = start_x + t * dx, start_y + t * dy

    hit = (qx - cx) ** 2 + (qy - cy) ** 2 <= (radius + blade_radius) ** 2
    return hit, t, atan2(by - ay, bx - ax), (qx, qy)


def resolve_swipe_hits(
    seg_start: Point,
    seg_end: Point,
    finger_speed: float,
    targets: Iterable[CircleTarget],
    *,
    motion_span: tuple[float, float] = (0.0, 1.0),
) -> list[SwipeHit]:
    """Return unsliced targets in swipe order, preserving input order for ties."""
    # Between camera updates a consumed segment can still have a high speed.
    if finger_speed < config.MIN_SLICE_SPEED or seg_start == seg_end:
        return []

    hits = []
    for target in targets:
        if target.sliced:
            continue
        start, end = target.prev_pos, target.pos
        if motion_span != (0.0, 1.0):
            a, b = motion_span
            x, y = start
            dx, dy = end[0] - x, end[1] - y
            start = (x + a * dx, y + a * dy)
            end = (x + b * dx, y + b * dy)
        hit, t, angle, point = swept_segment_circle(seg_start, seg_end, start, end, target.radius)
        if hit:
            hits.append(SwipeHit(target, t, angle, point))
    hits.sort(key=lambda hit: hit.t)
    return hits
