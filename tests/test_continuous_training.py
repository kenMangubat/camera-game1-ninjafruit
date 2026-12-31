"""Repeated personal training, validation boundaries and interrupted saves."""
from dataclasses import replace
import json
from uuid import uuid4

import pygame
import pytest

from src import config
from src.app import GameApp
from src.vision.personalization import (
    STEPS, FingerProfile, Recorder, Trial, fit_sessions, save_progress, validation_indices,
)
from src.vision.training_store import TrainingStore

OPEN = (0.98, 1.4, 0.92)
FIST = (0.47, 0.62, 0.44)


def batch(lead=0.9, jitter=4.0, pointing=OPEN):
    result = []
    for step in STEPS:
        if step.end:
            result.append(Trial(pointing, 10, xx=10000, xy=10000*lead, yy=10000, gap=.05))
        elif step.kind == "hold":
            result.append(Trial(pointing, 22, jitter=jitter, gap=.04))
        else:
            result.append(Trial(FIST, 22))
    return result


def test_cumulative_fit_has_fixed_disjoint_validation_samples():
    first, second = batch(), batch(.7, 14, (.94, 1.3, .86))
    candidate, report = fit_sessions([first, second], None)
    assert (report["training"], report["validation"]) == (72, 20)
    assert candidate.pointing == pytest.approx((.96, 1.35, .89))
    assert candidate.hold_alpha == round(.52 / (1+9/24), 2)
    assert .7 < candidate.lead < .9
    assert report["after"]["motion_count"] == 12
    for number, rows in enumerate((first, second)):
        reserved = validation_indices(number)
        assert [sum(STEPS[i].kind == k for i in reserved) for k in ("hold", "fist", "swipe")] == [2, 2, 6]
        for i in reserved:
            if STEPS[i].kind == "hold":
                rows[i] = replace(rows[i], jitter=50)
            if STEPS[i].end:
                rows[i] = replace(rows[i], xy=2500)
    same, worse = fit_sessions([first, second], None)
    assert same == candidate
    assert not worse["accepted"] and worse["reason"] == "Higher motion error"


def test_newest_regression_overrides_historical_gain():
    # Old sessions prefer a longer lead, the latest session prefers defaults.
    _, report = fit_sessions([batch(1), batch(1), batch(.58)], None)
    assert report["after"]["error"] < report["before"]["error"]
    assert report["recent_after"]["error"] > report["recent_before"]["error"]
    assert not report["accepted"]


def test_pose_regression_overrides_better_motion():
    rows = batch(lead=.95)
    previous = FingerProfile(OPEN, FIST, .42, .58, .12)
    for i in validation_indices(0):
        if STEPS[i].kind == "fist":
            rows[i] = replace(rows[i], pose=(.8, .9, .55))
    for i in range(10, 16):
        if i not in validation_indices(0):
            rows[i] = replace(rows[i], pose=(.1, .2, .15))
    _, report = fit_sessions([rows], previous)
    assert report["after"]["error"] < report["before"]["error"]
    assert report["reason"] == "Lower fist pose accuracy"
    assert not report["accepted"]


def test_unverified_motion_and_ties_do_not_replace_profile():
    previous = FingerProfile(OPEN, FIST, .42, .58, .12)
    _, report = fit_sessions([batch(.58)], previous)
    assert not report["accepted"] and report["reason"] == "No measurable gain"
    rows = batch()
    for i in validation_indices(0):
        if STEPS[i].end:
            rows[i] = Trial(OPEN, 2, gap=.14)
    _, report = fit_sessions([rows], previous)
    assert report["after"]["error"] is None and not report["accepted"]


def test_hold_replay_can_improve_or_block_a_profile():
    rows = batch(lead=.58)
    step = STEPS[0]
    recorder = Recorder(step)
    for i in range(23):
        hold = recorder.add(i/30, (640+(-1)**i*2, 310), OPEN)
    assert len(hold.hold_rms) == 31
    for i in validation_indices(0):
        if STEPS[i].kind == "hold":
            rows[i] = hold
    _, improved = fit_sessions([rows], None)
    assert improved["after"]["jitter"] < improved["before"]["jitter"]
    assert improved["accepted"]
    previous = FingerProfile(OPEN, FIST, .25, .3, .12)
    _, worse = fit_sessions([rows], previous)
    assert worse["reason"] == "Higher hold jitter" and not worse["accepted"]


@pytest.mark.parametrize("index,trial", [
    (0, Trial(OPEN, 8, jitter=70)), (1, Trial(OPEN, 10, misses=11)),
    (10, Trial(OPEN, 20)), (16, Trial(FIST, 12)), (17, Trial(OPEN, 2, gap=.5)),
    (18, Trial(OPEN, 3, xx=1, xy=9, yy=1)), (19, Trial(OPEN, 1)),
    (20, Trial(OPEN, 3, gap=float("nan"))),
])
def test_bad_samples_cannot_enter_archive(tmp_path, index, trial):
    rows = batch()
    rows[index] = trial
    store = TrainingStore(tmp_path / "profile.json")
    with pytest.raises(ValueError):
        store.complete(uuid4().hex, rows, 0)
    assert not store.history and not store.path.exists()


def test_reject_then_redo_noisy_or_abnormal_motion():
    step = STEPS[16]
    recorder = Recorder(step)
    for i, pos in enumerate((step.start, (800, 340), (440, 340), (831, 340), (430, 340), step.end)):
        assert recorder.add(i*.05, pos, OPEN) is None
    assert recorder.rejection and not recorder.armed
    assert recorder.add(1, step.start, OPEN) is None
    assert recorder.add(1.1, step.end, OPEN).frames == 2
    recorder = Recorder(STEPS[0])
    for i in range(9):
        assert recorder.add(i/10, (640+(-1)**i*65, 310), OPEN) is None
    assert recorder.rejection and not recorder.points


def test_legacy_profile_retained_rejections_count_and_restore(tmp_path):
    path = tmp_path / "profile.json"
    original = FingerProfile(OPEN, FIST, .42, .58, .12)
    original.save(path, {"trials": 46})
    legacy = FingerProfile.load(path)
    store = TrainingStore.load(path)
    assert store.active == 1 and not store.history
    assert store.complete(uuid4().hex, batch(), 2)["accepted"]
    assert store.active == 2 and store.parent == 1
    trained = FingerProfile.load(path)
    assert trained.lead > legacy.lead
    store = TrainingStore.load(path)
    conflicting = batch(.25)
    for i in validation_indices(1):
        if STEPS[i].end:
            conflicting[i] = replace(conflicting[i], xy=9000)
    assert not store.complete(uuid4().hex, conflicting, 3)["accepted"]
    assert store.active == 2 and FingerProfile.load(path) == trained
    assert store.history[-1]["training"] == 72
    assert store.complete(uuid4().hex, batch(.65), 0)["training"] == 108
    while store.active > 1:
        store.restore()
    assert FingerProfile.load(path) == legacy
    assert len(TrainingStore.load(path).history) == 3
    assert store.versions[0]["legacy_report"] == {"trials": 46}


def test_interrupted_commit_and_duplicate_checkpoint(tmp_path, monkeypatch):
    path = tmp_path / "profile.json"
    store = TrainingStore(path)
    key = uuid4().hex
    with monkeypatch.context() as m:
        def fail(*args):
            raise OSError("disk full")
        m.setattr(store, "_commit", fail)
        with pytest.raises(OSError):
            store.complete(key, batch(), 0)
        assert not store.history and not store.active and not path.exists()
    report = store.complete(key, batch(), 0)
    store = TrainingStore.load(path)
    assert store.complete(key, batch(), 0) == report
    assert len(store.history) == 1
    store._batch_path(key).write_text("null")
    saved = path.read_bytes()
    with pytest.raises(ValueError, match="Cannot read saved session"):
        store.complete(uuid4().hex, batch(), 0)
    assert saved == path.read_bytes()


def test_invalid_history_is_preserved(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text('{"version": 2, "active": 3, "versions": [], "history": []}')
    original = path.read_bytes()
    assert FingerProfile.load(path) is None
    with pytest.raises(ValueError, match="Original file preserved"):
        TrainingStore.load(path)
    assert path.read_bytes() == original


def test_dashboard_history_rollback_and_resume(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    monkeypatch.setattr(config, "FINGER_PROGRESS_PATH", tmp_path / "progress.json")
    monkeypatch.setattr(config, "FINGER_PROFILE_PATH", tmp_path / "profile.json")
    store = TrainingStore(config.FINGER_PROFILE_PATH)
    for _ in range(8):
        key = uuid4().hex
        store.complete(key, batch(), 1)
    # Simulate closing after committing but before resetting the checkpoint.
    save_progress(batch(), config.FINGER_PROGRESS_PATH, key)
    app = GameApp(start_vision=False, start_audio=False, start_fullscreen=False)
    try:
        app.start()
        app.change_state("training")
        trainer = app.active_state

        def press(key):
            trainer.handle_event(pygame.event.Event(pygame.KEYDOWN, key=key))
            trainer.render(app.screen, app._effects_surf, 0)

        assert not trainer.rows and trainer.session_id != key
        assert len(trainer.store.history) == 8
        press(pygame.K_h)
        press(pygame.K_RIGHT)
        assert trainer.page == 1
        press(pygame.K_ESCAPE)
        press(pygame.K_b)
        press(pygame.K_ESCAPE)
        assert app.profile is not None
        press(pygame.K_b)
        press(pygame.K_RETURN)
        assert app.profile == FingerProfile.load(config.FINGER_PROFILE_PATH)
        assert app.track_manager._lead == app.profile.lead
        while trainer.store.active:
            press(pygame.K_b)
            press(pygame.K_RETURN)
        assert app.profile is None and app.track_manager._lead == .58
        assert len(json.loads(config.FINGER_PROFILE_PATH.read_text())["history"]) == 8
    finally:
        app.shutdown()
