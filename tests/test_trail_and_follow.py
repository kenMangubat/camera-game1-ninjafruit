"""The visible trail cuts fruit, and the tracking view keeps up with a fast hand."""
from types import SimpleNamespace

import cv2
import numpy as np
import pygame
import pytest

from src import config
from src.core.arena import PlayerArena
from src.core.entities import Bomb, Fruit
from src.vision.finger_tracks import FingerTrackManager
from src.vision.hand_follow import HandWindow


@pytest.fixture
def arena():
    pygame.init()
    result = PlayerArena(pygame.Rect(0, 0, 640, 720))
    result.spawner.until_wave = 99
    return result


def _swipe(points, fps=60):
    manager = FingerTrackManager(single_hand_mode=True)
    for i, point in enumerate(points):
        manager.advance_all_slice_segments()
        manager.update_detections([point], i / fps)
        manager.step_all_tails(1 / fps)
    return manager


def test_lingering_trail_cuts_once_away_from_the_fingertip(arena):
    track = _swipe([(100, 300), (240, 300), (380, 300), (520, 300)]).get_primary_track()
    fruit = Fruit((350, 300), (0, 0), kind="kiwi", gravity=0)
    assert abs(track.display_pos[0] - fruit.pos[0]) > fruit.radius + 30
    arena.targets = [fruit]
    arena.update(1 / 60, None, track.trail_segments())  # no new camera reading
    assert arena.score == arena.last_sliced_count * 10 == 10
    arena.update(1 / 60, None, track.trail_segments())
    assert arena.score == 10


def test_trail_needs_contact_ignores_bombs_and_stays_in_its_lane(arena):
    trail = [((100, 300), (500, 300), 6.0)]
    arena.targets = [Fruit((300, 300 + 34 + 8), (0, 0), kind="kiwi", gravity=0),
                     Bomb((300, 300), (0, 0), gravity=0)]
    arena.update(1 / 60, None, trail)
    assert arena.score == 0 and arena.sub_state == "running" and len(arena.targets) == 2
    arena.targets = [Fruit((630, 300), (0, 0), kind="kiwi", gravity=0)]
    arena.update(1 / 60, None, [((650, 300), (900, 300), 6.0)])
    assert arena.score == 0


def test_resting_or_trembling_finger_has_no_cutting_trail():
    still = [(300 + (-1) ** i * 3, 300) for i in range(40)]
    assert _swipe(still).get_primary_track().trail_segments() == []
    manager = _swipe([(100, 300), (400, 300)])
    assert manager.get_primary_track().trail_segments()
    manager.step_all_tails(config.TAIL_CIRCLE_LIFETIME_S)
    assert manager.get_primary_track().trail_segments() == []


def test_display_includes_camera_delay_and_moves_until_the_next_reading():
    manager = FingerTrackManager(single_hand_mode=True)
    manager.freshness_s = 0.10
    for i in range(6):
        manager.update_detections([(100 + 80 * i, 300)], i / 15 + 0.04, sample_s=i / 15)
    track = manager.get_primary_track()
    assert track.smooth_pos[0] < track.display_pos[0] <= 500 + 0.04 * 1200
    seen = [track.display_pos[0]]
    for step in (1, 2, 3, 4):
        manager.tick(5 / 15 + 0.04 + step / 60, dt=1 / 60)
        seen.append(track.display_pos[0])
    assert all(b > a for a, b in zip(seen, seen[1:]))
    assert track.dwell_pos == (500, 300)  # prediction never operates buttons


def _hand_frame(x, y=240):
    rng = np.random.default_rng(3)
    rgb = cv2.resize(rng.integers(60, 120, (12, 16, 3), dtype=np.uint8), (640, 480))
    if x is not None:
        cv2.rectangle(rgb, (x - 40, y - 60), (x + 40, y + 60), (225, 170, 140), -1)
        for k in range(-30, 31, 15):
            cv2.line(rgb, (x + k, y - 60), (x + k, y), (110, 70, 50), 3)
    return rgb


def _points(x, box=(0, 0, 640, 480), y=240):
    left, top, w, h = box
    return [SimpleNamespace(x=(px - left) / w, y=(py - top) / h)
            for px, py in ((x - 40, y - 60), (x + 40, y + 60))]


def test_view_moves_with_a_fast_hand_and_restores_frame_coordinates():
    window = HandWindow()
    picture, box = window.view(_hand_frame(150), 0)
    assert box == (0, 0, 640, 480)
    window.measured(picture, _points(150), box, 0)
    frame = _hand_frame(420)
    picture, box = window.view(frame, 33_000_000)
    assert box[2:] == (640, 480) and box[0] == pytest.approx(270, abs=5)
    found = _points(420, box)
    # The hand is still where MediaPipe last saw it.
    assert found[0].x * 640 == pytest.approx(110, abs=5)
    window.to_frame(found, box, 640, 480)
    assert found[0].x * 640 == pytest.approx(380) and found[1].y * 480 == pytest.approx(300)


def test_lost_hand_is_searched_close_up_then_everywhere_then_forgotten():
    window = HandWindow()
    window.measured(_hand_frame(150), _points(150), (0, 0, 640, 480), 0)
    frame = _hand_frame(420)
    window.view(frame, 33_000_000)
    assert window.just_lost
    picture, box = window.close_up(frame)
    assert picture.shape[:2] == (box[3], box[2]) == (174, 174)
    assert box[0] + box[2] / 2 == pytest.approx(420, abs=5)
    window.missed()
    assert not window.just_lost
    assert window.view(frame, 66_000_000)[1] == (0, 0, 640, 480)
    window.missed()
    assert window.view(frame, 99_000_000)[1][2] == 174
    assert window.view(_hand_frame(None), 900_000_000)[1] == (0, 0, 640, 480)
    assert not window.active
