"""Camera-independent checks of hand geometry, traced curves, and live prediction."""
from dataclasses import replace
from math import cos, radians, sin
from types import SimpleNamespace

import pytest

from src.vision.finger_tracks import FingerTrackManager
from src.vision.index_pose import EXAMPLES, JOINTS, IndexPoseModel, features, plausible_tip
from src.vision.personalization import (
    CURVES, STEPS, FingerProfile, Recorder, Trial, fit_sessions, validation_indices,
)


OPEN = (.98, 1.4, .92)
FIST = (.47, .62, .44)


@pytest.mark.parametrize("angle", (0, 40, 90, 135, 180, 255, 315))
def test_edge_on_palm_and_bent_wrist(angle):
    # Collinear palm projection, index extended sideways at a flexed wrist.
    points = [(0, 0), (0, 100), (38, 75), (64, 57), (85, 42), (0, 105), (0, 92)]
    a = radians(angle)
    rotated = [(3 + .5*(x*cos(a)-y*sin(a)), 8 + .5*(x*sin(a)+y*cos(a))) for x, y in points]
    assert features(rotated) == pytest.approx(features(points))
    model = IndexPoseModel()
    pose, extended = model.measure(rotated, [])
    assert extended and pose[1] > 1.1
    assert model.extended([(0, 0)]*7, [(x, 0, -y) for x, y in rotated])
    assert not model.extended(EXAMPLES[-1][1], [])


def test_fallback_and_tip_guard():
    points = EXAMPLES[1][1]
    measured, extended = IndexPoseModel().measure(points, [(0, 0, 0)]*7)
    assert extended and measured == features(points)
    hand = [SimpleNamespace(x=0, y=0) for _ in range(21)]
    for i, (x, y) in zip(JOINTS, points):
        hand[i] = SimpleNamespace(x=(x+320)/640, y=(y+450)/480)
    assert plausible_tip(hand, 640, 480)
    hand[8].x += .75
    assert not plausible_tip(hand, 640, 480)
    hand[8].x = float("nan")
    assert not plausible_tip(hand, 640, 480)
    assert not plausible_tip(hand[:8], 640, 480)


@pytest.mark.parametrize("fps", (8, 15, 30, 60))
@pytest.mark.parametrize("seconds", (.7, 1.5, 2))
def test_curves_in_both_directions_across_camera_rates(fps, seconds):
    for i in CURVES:
        p = STEPS[i]
        recorder = Recorder(p)
        frames = round(fps * seconds)
        for n in range(frames+1):
            row = recorder.add(n/fps, p.point(n/frames), OPEN)
            if row:
                break
        assert row and row.curve and row.xx > 0 and row.yy > 0
        assert recorder.gates_passed == 2


@pytest.mark.parametrize("index", CURVES)
def test_straight_shortcuts_and_skipped_rings_cannot_count(index):
    p = STEPS[index]
    r = Recorder(p)
    for n in range(11):
        assert r.add(n/20, (p.point(n/10)[0], 340), OPEN) is None
        if r.rejection:
            break
    assert r.rejection and not r.armed
    for n, pos in enumerate([p.start, *reversed(p.gates()), p.end]):
        assert r.add(1+n/12, pos, OPEN) is None
    assert r.rejection


def session():
    return [Trial(FIST if step.kind == "fist" else OPEN, 12, jitter=4,
                  xx=10000, xy=9000, yy=10000, curve=bool(step.bend)) for step in STEPS]


def test_mixed_archive_turn_only_update_and_regression_guard():
    previous = FingerProfile(OPEN, FIST, .4, .4, .15)
    old = [replace(row, curve=False) for row in session()]
    new = session()
    # Straight training samples disagree with validation, but curves improve.
    for number, rows in enumerate((old, new)):
        for i in validation_indices(number, curves=bool(number)):
            if STEPS[i].end and not rows[i].curve:
                rows[i] = replace(rows[i], xy=4000)
    candidate, report = fit_sessions([old, new], previous)
    assert report["accepted"] and report["reason"] == "Improved turns only"
    assert candidate.curve_lead > previous.lead
    assert replace(candidate, curve_lead=None) == previous
    assert report["after"]["curve_count"] == 2
    assert report["after"]["motion_count"] == 10
    assert report["after"]["curve_error"] < report["before"]["curve_error"]
    assert report["after"]["error"] == report["before"]["error"]

    # Change reserved turns only. They must not influence the fitted lead.
    for i in validation_indices(1, curves=True):
        if new[i].curve:
            new[i] = replace(new[i], xy=4000)
    worse, report = fit_sessions([old, new], previous)
    assert worse.curve_lead == candidate.curve_lead
    assert not report["accepted"]


def test_live_turn_prediction_never_changes_cut_or_dwell_position():
    profile = FingerProfile(OPEN, FIST, .4, .9, .15, curve_lead=.3)
    manager = FingerTrackManager(single_hand_mode=True)
    manager.set_profile(profile)
    manager.update_detections([(100, 300)], 0)
    manager.update_detections([(150, 300)], .04)
    track = manager.get_primary_track()
    manager.tick(.05, dt=.01)
    assert not track.turning
    assert track.display_pos[0] == pytest.approx(150 + .01*.9*track.velocity[0])
    manager.advance_all_slice_segments()
    manager.update_detections([(175, 250)], .08)
    manager.tick(.09, dt=.01)
    assert track.turning
    assert track.display_pos[1] == pytest.approx(250 + .01*.3*track.velocity[1])
    assert track.dwell_pos == track.smooth_pos == (175, 250)
    assert track.prev_slice_pos == (150, 300)
    manager.set_profile(replace(profile, curve_lead=None))
    assert manager._curve_lead == .9
