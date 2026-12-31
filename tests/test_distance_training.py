"""Distance training uses isolated checkpoints and synthetic camera measurements."""
from dataclasses import replace
from itertools import combinations
from math import dist
from types import SimpleNamespace

import pygame
import pytest

from src import config
from src.app import GameApp
from src.vision.distance import palm_span
from src.vision.finger_tracks import FingerTrackManager
from src.vision.personalization import (
    ALL_STEPS, STEPS, Recorder, checkpoint, fit_sessions, save_progress, session_prompts,
)
from src.vision.tracker_thread import LandmarksSnapshot
from src.vision.training_store import TrainingStore
from tests.test_personalization import OPEN, gestures


def distance_session():
    rows = []
    for step in ALL_STEPS:
        r = Recorder(step, .16)
        for t, pos, pose in gestures(step):
            if step.far:
                pos = step.start[0] + (pos[0] - step.start[0]) * 3, pos[1]
            trial = r.add(t, pos, pose, .10 if step.far else .16)
            if trial:
                rows.append(trial)
                break
    assert len(rows) == 54
    return rows


def test_hand_scale_does_not_depend_on_camera_resolution_or_index_position():
    hand = [SimpleNamespace(x=.5, y=.5) for _ in range(21)]
    hand[9].y = .3
    hand[5].x = .45
    hand[17].x = .55
    assert palm_span(hand, 640, 480) == pytest.approx(.15)
    hand[8].x = .9
    assert palm_span(hand, 1280, 960) == pytest.approx(.15)
    hand[9].y = float("nan")
    assert palm_span(hand, 640, 480) is None
    assert palm_span([], 640, 480) is None


def test_layout_changes_by_run_and_resumes_without_repeating_positions(tmp_path):
    key = "a"*32
    steps = session_prompts(key)
    assert steps != session_prompts("b"*32)
    for n in range(20):
        layout = session_prompts(f"{n:032x}")
        holds = [step.start for step in layout if step.kind == "hold"]
        assert len(holds) == 18
        assert min(dist(a, b) for a, b in combinations(holds, 2)) > 76
        for step in layout:
            if step.far:
                x, y = step.start
                assert 380 <= x <= 900 and 230 <= y <= 490
            if step.end:
                for i in range(21):
                    x, y = step.point(i/20)
                    assert 80 < x < 1200 and 153 <= y <= 526
    path = tmp_path / "checkpoint.json"
    save_progress(distance_session()[:50], path, key, 2)
    resumed, rows, retries = checkpoint(path)
    assert session_prompts(resumed) == steps and len(rows) == 50 and retries == 2


def test_far_prompts_require_real_size_change():
    step = ALL_STEPS[-1]
    r = Recorder(step, .16)
    for t, pos, pose in gestures(step):
        assert r.add(t, pos, pose, .156) is None
    assert not r.points and "Step back" in r.message
    for t, pos, pose in gestures(step):
        row = r.add(t+1, pos, pose, .11)
        if row:
            break
    assert row.palm_size == pytest.approx(.11)
    assert row.far_rms and row.hold_rms


def test_mixed_history_distance_only_update_and_rollback(tmp_path):
    rows = distance_session()
    old = [replace(t, palm_size=None, far_rms=()) for t in rows[:len(STEPS)]]
    store = TrainingStore(tmp_path / "profile.json")
    store.complete("a"*32, old, 0)
    previous = store.profile
    assert previous and previous.far_threshold is None
    result = store.complete("b"*32, rows, 0)
    assert result["accepted"] and result["reason"] == "Improved distance only"
    assert result["training"] == 78 and result["validation"] == 22
    assert result["after"]["far_jitter"] < result["before"]["far_jitter"]
    store = TrainingStore.load(store.path)
    assert store.profile.far_threshold == pytest.approx(.13)
    assert replace(store.profile, far_threshold=None, far_radius=None) == previous
    store.restore()
    assert store.profile == previous and len(store.history) == 2


def test_far_validation_is_separate_from_fit_and_can_block_activation():
    rows = distance_session()
    baseline, _ = fit_sessions([rows[:46]], None)
    candidate, report = fit_sessions([rows], baseline)
    assert candidate.far_threshold is not None
    assert report["accepted"]
    for i in (46, 50):
        rows[i] = replace(rows[i], jitter=1, far_rms=(80.,)*6)
    blocked, report = fit_sessions([rows], baseline)
    assert not report["accepted"] and blocked.far_threshold is None


@pytest.mark.parametrize("fps", (15, 30, 60))
def test_far_jitter_and_immediate_swipe_release(fps):
    profile, _ = fit_sessions([distance_session()], None)

    def replay(size):
        manager = FingerTrackManager(single_hand_mode=True)
        manager.set_profile(profile)
        points = []
        for i in range(24):
            manager.update_detections([(640+(-1)**i*12, 300)], i/fps, palm_size=size)
            points.append(manager.get_primary_track().smooth_pos)
        motion = sum(dist(a, b) for a, b in zip(points, points[1:]))
        return manager, motion

    near, normal_shake = replay(.16)
    far, far_shake = replay(.1)
    assert far_shake < normal_shake / 2
    assert not near.get_primary_track().far and far.get_primary_track().far
    far.update_detections([(940, 280)], 24/fps, palm_size=.10)
    assert far.get_primary_track().smooth_pos == (940, 280)
    # Two small, aligned movements should also release the filter.
    far.update_detections([(950, 280)], 25/fps, palm_size=.10)
    far.update_detections([(960, 280)], 26/fps, palm_size=.10)
    assert far.get_primary_track().smooth_pos == (960, 280)
    far.update_detections([], 27/fps)
    assert far.get_primary_track().dwell_pos is None
    far.update_detections([(860, 280)], 28/fps, palm_size=.10)
    assert far.get_primary_track().prev_slice_pos == (860, 280)


def test_finish_without_far_holds_and_gameplay_scope(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    monkeypatch.setattr(config, "FINGER_PROGRESS_PATH", tmp_path / "progress.json")
    monkeypatch.setattr(config, "FINGER_PROFILE_PATH", tmp_path / "profile.json")
    rows = distance_session()
    save_progress(rows[:48], config.FINGER_PROGRESS_PATH, "c"*32)
    app = GameApp(start_vision=False, start_audio=False, start_fullscreen=False)
    try:
        app.start()
        app.change_state("training")
        trainer = app.active_state
        assert trainer.recorder.prompt.far
        trainer.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s))
        assert trainer.report["trials"] == 46
        assert trainer.report["after"]["far_jitter"] is None
        assert not checkpoint(config.FINGER_PROGRESS_PATH)[1]
        profile, _ = fit_sessions([rows], None)
        app.apply_profile(profile)
        for i, state in enumerate(("play_sp", "menu")):
            app.change_state(state)
            for j in range(2):
                n = i*2 + j + 1
                app._landmarks_slot.put(LandmarksSnapshot(
                    ((.5, .5),), n, n, int(n/30 * 1e9), 640, 480, palm_size=.1))
                app.step(1/30, n/30)
            assert app.track_manager.get_primary_track().far == (state == "play_sp")
    finally:
        app.shutdown()
