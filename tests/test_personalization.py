"""Use isolated paths for synthetic trials so a player's profile stays untouched."""
from dataclasses import replace

import pygame
import pytest

from src import config
from src.app import GameApp
from src.vision.index_pose import AIMS, IndexPoseModel
from src.vision.finger_tracks import FingerTrackManager
from src.vision.personalization import (
    FingerProfile, Recorder, STEPS, Trial, fit, load_progress, save_progress,
)

OPEN = (0.98, 1.4, 0.92)
FIST = (0.47, 0.62, 0.44)


def gestures(step):
    if step.kind == "fist":
        yield 0.0, (650, 355), OPEN
        for i in range(1, 26):
            yield i / 30, (640, 360), FIST
    elif step.end:
        for i in range(9):
            yield i / 30, step.start, OPEN
        for i in range(1, 13):
            t = i / 12
            yield (8+i)/30, step.point(t), OPEN
    else:
        for i in range(24):
            yield i/30, (step.start[0] + (-1)**i * 4, step.start[1]), OPEN


def test_personal_training_full_session(monkeypatch, tmp_path):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    monkeypatch.setattr(config, "FINGER_PROGRESS_PATH", tmp_path / "progress.json")
    monkeypatch.setattr(config, "FINGER_PROFILE_PATH", tmp_path / "profile.json")
    app = GameApp(start_vision=False, start_audio=False, start_fullscreen=False)
    try:
        app.start()
        app.active_state.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_t))
        trainer = app.active_state
        assert trainer.paused
        trainer.render(app.screen, app._effects_surf, 0)
        trainer.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        for idx, step in enumerate(trainer.steps):
            trainer.wait = 0
            assert len(trainer.rows) == idx
            if idx in (0, 10, 16, 20, 24, 45, 46, 51):
                trainer.render(app.screen, app._effects_surf, 0)
            app.training_samples = [(*reading, .09 if step.far else .15, AIMS.get(step.aim))
                                    for reading in gestures(step)]
            trainer.update(1/30, 1, True)
            if idx == 9:
                app.change_state("menu")
                app.change_state("training")
                assert len(trainer.rows) == 10 and app.profile is None
                trainer.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
        assert trainer.report["pose_leave_one_out_correct"] == 54
        assert trainer.report["training"] == 42
        assert trainer.report["angles"] == 9
        assert trainer.report["validation"] == 12
        assert trainer.report["swipes_with_motion_pairs"] == 30
        assert trainer.report["after"]["curve_count"] == 2
        trainer.render(app.screen, app._effects_surf, 0)
        profile = FingerProfile.load(config.FINGER_PROFILE_PATH)
        assert profile.hold_alpha < config.SMOOTH_ALPHA_MIN
        assert profile.lead > 0.58
        assert tuple(IndexPoseModel(profile).centers[True]) == OPEN
        assert app.track_manager._lead == profile.lead
        assert app.track_manager._curve_lead == profile.curve_lead
        assert not load_progress(config.FINGER_PROGRESS_PATH)
    finally:
        app.shutdown()


def test_missing_hand_bad_profiles_and_incomplete_trials(tmp_path):
    recorder = Recorder(STEPS[0])
    for i in range(200):
        assert recorder.add(i / 30, None, None) is None
    path = tmp_path / "progress.json"
    path.write_text("null")
    assert load_progress(path) == []
    assert FingerProfile.load(path) is None
    trial = Trial(OPEN, 20)
    save_progress([trial], path)
    assert tuple(load_progress(path)[0].pose) == OPEN
    with pytest.raises(ValueError):
        fit([trial])
    with pytest.raises(ValueError):
        fit([trial] * len(STEPS))
    rows = [replace(trial, pose=FIST) if p.kind == "fist" else trial for p in STEPS]
    assert fit(rows)[0].lead == 0.58


def test_swipe_requires_measured_start_and_end():
    step = STEPS[16]
    record = Recorder(step)
    for i in range(30):
        assert record.add(i/30, step.end, OPEN) is None
    assert not record.armed
    for i in range(9):
        assert record.add(1+i/30, step.start, OPEN) is None
    assert record.armed
    assert record.add(2.1, step.end, OPEN) is None
    assert not record.armed


def test_two_frame_swipe_saves_and_resumes(tmp_path):
    step = STEPS[16]
    record = Recorder(step)
    assert record.add(0.0, step.start, OPEN) is None
    assert record.add(0.07, None, None) is None
    swipe = record.add(0.14, step.end, OPEN)
    assert swipe.frames == 2 and swipe.misses == 1
    rows = [Trial(FIST if p.kind == "fist" else OPEN, 12) for p in STEPS[:16]]
    path = tmp_path / "progress.json"
    save_progress(rows + [swipe], path)
    assert len(load_progress(path)) == 17


def test_camera_cadence_does_not_interrupt_a_hold_but_real_miss_does():
    rows = [Trial(FIST if p.kind == "fist" else OPEN, 12, gap=0.08) for p in STEPS]
    profile, _ = fit(rows)
    manager = FingerTrackManager(single_hand_mode=True)
    manager.set_profile(profile)
    manager.update_detections([(640, 360)], 0)
    manager.tick(0.078, dt=1/60)
    assert manager.get_primary_track().dwell_pos == (640, 360)
    manager.update_detections([], 0.08)
    assert manager.get_primary_track().dwell_pos is None
    assert 0.15 < profile.recovery_s <= 0.18
