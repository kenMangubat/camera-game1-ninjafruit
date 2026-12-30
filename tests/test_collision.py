"""Continuous collision and swipe ordering tests."""

from dataclasses import dataclass
from math import pi

import pytest

from src.core.collision import Point, resolve_swipe_hits, swept_segment_circle


@dataclass
class Target:
    prev_pos: Point
    pos: Point
    radius: float = 32.0
    sliced: bool = False


START = (100, 360)
END = (900, 360)
CENTER = (500, 360)


@pytest.mark.parametrize("radius", [32, 34])
def test_fast_swipe_cannot_skip_fruit(radius):
    target = Target(CENTER, CENTER, radius)
    hit, = resolve_swipe_hits(START, END, 48000, [target])
    assert hit.target is target
    assert hit.t == 0.5
    assert hit.closest_pt == CENTER
    assert hit.cut_angle_rad == 0.0


@pytest.mark.parametrize("offset, expected", [(38, True), (40, False)])
def test_blade_tangent_and_two_pixel_miss(offset, expected):
    center = (500, 360 + offset)
    hit, t, _, point = swept_segment_circle(START, END, center, center, 32)
    assert hit is expected
    assert t == 0.5
    assert point == CENTER


@pytest.mark.parametrize("x, t, point", [(60, 0.0, START), (940, 1.0, END)])
def test_projection_stops_at_endpoints(x, t, point):
    center = (x, 360)
    assert swept_segment_circle(START, END, center, center, 32) == (False, t, 0, point)


def test_opposing_motion_crosses_between_frames():
    target = Target((800, 460), (0, 260))
    hit, = resolve_swipe_hits(START, (700, 360), 18000, [target])
    assert hit.t == 0.5
    assert hit.closest_pt == target.pos
    assert hit.cut_angle_rad == 0.0


def test_paths_cross_at_different_times():
    target = Target((300, 60), (300, 460))
    assert resolve_swipe_hits(START, END, 24000, [target]) == []


@pytest.mark.parametrize("offset, expected", [(30, True), (50, False)])
def test_equal_velocity_uses_final_endpoint(offset, expected):
    hit, t, angle, point = swept_segment_circle(
        (0, 0), (0, -100), (offset, 0), (offset, -100), 32
    )
    assert (hit, t, angle, point) == (expected, 1.0, -pi / 2, (0, -100))


@pytest.mark.parametrize("speed, count", [(0, 0), (139.99, 0), (140, 1)])
def test_minimum_speed_is_inclusive(speed, count):
    target = Target(CENTER, CENTER)
    assert len(resolve_swipe_hits((499, 360), (501, 360), speed, [target])) == count


def test_stationary_finger_with_stale_speed_cannot_cut_moving_fruit():
    assert resolve_swipe_hits(CENTER, CENTER, 1000, [Target(START, END)]) == []


def test_reverse_swipe_orders_hits_and_skips_sliced_targets():
    left = Target((300, 360), (300, 360))
    middle = Target(CENTER, CENTER)
    right = Target((700, 360), (700, 360))
    sliced = Target(END, END, sliced=True)
    hits = resolve_swipe_hits(END, START, 24000, [left, sliced, right, middle])
    assert [hit.target for hit in hits] == [right, middle, left]
    assert [hit.t for hit in hits] == [0.25, 0.5, 0.75]
    assert all(hit.cut_angle_rad == pi for hit in hits)
