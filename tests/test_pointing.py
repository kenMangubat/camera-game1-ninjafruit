"""Controlled landmark projections, detector retries and non-interactive previews."""
from threading import Event
from time import perf_counter_ns
from types import SimpleNamespace

import numpy as np
import pygame
import pytest

from src import config
from src.states.training_state import TrainingState
from src.vision.camera_thread import FrameSnapshot, LatestFrameSlot
from src.vision.finger_tracks import FingerTrackManager
from src.vision.hand_follow import HandWindow
from src.vision.index_pose import AIMS, EXAMPLES, JOINTS, IndexPoseModel, joint_positions, matches_aim
from src.vision.personalization import Recorder, session_prompts
from src.vision.pointing import DetectorLight, IndexLocator, UprightView
from src.vision.tracker_thread import HandTrackerThread, LatestLandmarksSlot


def hand_at(aim="right", shift=0):
    # All projected landmarks originate from the same 3D hand, mirrored in x.
    vx, vy, vz = AIMS[aim]
    x, y = 300 + shift, 220
    points = [(x+12, y+35, 0)]*21
    points[0], points[9], points[17] = (x+15, y+90, 0), (x+24, y, 0), (x+69, y+10, 0)
    for i, length in enumerate((0, 34, 58, 78), start=5):
        points[i] = x+length*vx, y+length*vy, length*vz
    hand = [SimpleNamespace(x=x/640, y=y/480, z=z/640) for x, y, z in points]
    world = [SimpleNamespace(x=x/1000, y=y/1000, z=z/1000) for x, y, z in points]
    return hand, world


@pytest.mark.parametrize("aim", AIMS)
def test_all_angle_prompts_require_the_requested_orientation(aim):
    detector = IndexLocator()
    hand, world = hand_at(aim)
    check = detector.check(hand, world, 640, 480, 0)
    assert not check.suspect and matches_aim(check.axis, aim)
    xy, xyz = joint_positions(hand, world, 640, 480)
    pose, extended = IndexPoseModel().measure(xy, xyz)
    assert extended
    prompt = next(s for s in session_prompts("a"*32) if s.aim == aim)
    recorder = Recorder(prompt)
    wrong = "up" if aim != "up" else "down"
    for i in range(26):
        assert recorder.add(i/30, prompt.start, pose, .12, AIMS[wrong]) is None
    assert not recorder.points
    for i in range(23):
        trial = recorder.add(1+i/30, prompt.start, pose, .12, check.axis)
    assert trial and trial.aim == aim


def test_depth_survives_dynamic_view_and_fallback_without_world_landmarks():
    hand, _ = hand_at("toward camera")
    for point in hand:
        point.x = (point.x*640-200)/240
        point.y = (point.y*480-100)/240
        point.z *= 640/240
    HandWindow.to_frame(hand, (200, 100, 240, 240), 640, 480)
    check = IndexLocator().check(hand, [], 640, 480, 1)
    assert check.axis == pytest.approx((0, 0, -1)) and not check.suspect
    assert not matches_aim(check.axis, "up")


def test_brief_angle_flicker_is_excluded_from_hold():
    prompt = next(s for s in session_prompts("1"*32) if s.aim == "right")
    recorder = Recorder(prompt)
    for i in range(23):
        bad = i == 15
        trial = recorder.add(i/30, prompt.start, (.96, 1.3, .9), .12,
                             AIMS["down" if bad else "right"])
    assert trial.aim == "right" and trial.frames == 22 and trial.misses == 1


def test_any_angle_key_keeps_target_and_saves_an_unlabelled_hold(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "FINGER_PROFILE_PATH", tmp_path / "profile.json")
    monkeypatch.setattr(config, "FINGER_PROGRESS_PATH", tmp_path / "progress.json")
    app = SimpleNamespace()
    trainer = TrainingState(app)
    trainer.on_enter()
    trainer.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    for i in range(2):
        prompt = trainer.recorder.prompt
        if i:
            assert prompt.aim
            trainer.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a))
            assert trainer.recorder.prompt.start == prompt.start
            assert trainer.recorder.prompt.aim is None
        app.training_samples = [(j/30, prompt.start, (.96, 1.3, .9), .12, None) for j in range(23)]
        trainer.update(.5, 1, True)
    assert len(trainer.rows) == 2 and trainer.rows[-1].aim is None
    assert trainer.recorder.prompt.aim is not None


def test_curl_does_not_get_stretched_into_a_point():
    hand, _ = hand_at()
    for index, (x, y) in zip(JOINTS, EXAMPLES[-1][1]):
        hand[index] = SimpleNamespace(x=(x+350)/640, y=(y+375)/480, z=0)
    result = IndexLocator().check(hand, (), 640, 480, 0)
    assert not result.suspect and result.axis is None


@pytest.mark.parametrize("bad_index", (5, 7))
def test_collapsed_tip_is_held_briefly_but_not_learned(bad_index):
    locator = IndexLocator()
    hand, world = hand_at()
    check = locator.check(hand, world, 640, 480, 0)
    locator.remember(hand, 640, 480, 0, check)
    bad, _ = hand_at(shift=16)
    bad[8] = bad[bad_index]
    for depth in (world, ()):
        held = locator.check(bad, depth, 640, 480, 55_000_000)
        assert held.suspect and held.retry
        assert held.preview == pytest.approx((394/640, 220/480))
        assert locator.check(bad, depth, 640, 480, 121_000_000).preview is None
    normal, world = hand_at(shift=180)
    assert not locator.check(normal, world, 640, 480, 72_000_000).suspect


def test_tip_preview_cannot_drive_a_cutting_trail_or_dwell_and_breaks_reacquisition():
    manager = FingerTrackManager(single_hand_mode=True)
    manager.update_detections([(150, 250)], 0)
    manager.update_detections([(260, 250)], .033)
    track = manager.get_primary_track()
    assert track.trail_segments()
    manager.advance_all_slice_segments()
    manager.update_detections([], .066, tip_blocked=True, preview_point=(340, 250))
    assert track.display_pos == (340, 250)
    assert track.dwell_pos is None and not track.trail_segments()
    manager.update_detections([(490, 250)], .099)
    assert track.dwell_pos == track.prev_slice_pos == (490, 250)
    assert not track.trail_segments() and track.speed_px_s == 0


def test_recovery_preview_cannot_extend_an_existing_cutting_trail():
    manager = FingerTrackManager(single_hand_mode=True)
    manager.update_detections([(150, 250)], 0)
    manager.update_detections([(260, 250)], .033)
    track = manager.get_primary_track()
    measured = track.trail_segments()
    manager.update_detections([], .066, recovery_point=(400, 250))
    assert track.display_pos == (400, 250) and track.dwell_pos is None
    assert measured and track.trail_segments() == measured


def test_dark_image_is_lifted_without_editing_camera_or_clipping_highlights():
    light = DetectorLight()
    rgb = np.full((480, 640, 3), 28, np.uint8)
    rgb[0, 0] = [0, 120, 255]
    original = rgb.copy()
    enhanced = light.apply(rgb)
    assert light.level > 0 and np.all(rgb == original)
    assert 28 < enhanced[5, 5, 0] < 120
    assert enhanced[0, 0, 0] == 0 and enhanced[0, 0, 2] == 255
    bright = np.full_like(rgb, 145)
    assert light.apply(bright) is bright


def rotated_detection(view, shift):
    hand, world = hand_at(shift=shift)
    for p in hand:
        x, y = view.matrix @ (p.x*640, p.y*480, 1)
        p.x, p.y, p.z = x/view.side, y/view.side, p.z*640/view.side
    for p in world:
        p.x, p.y = view.matrix[:, :2] @ (p.x, p.y)
    assert hand[8].y < hand[5].y and hand[8].x == pytest.approx(hand[5].x)
    return SimpleNamespace(hand_landmarks=[hand], hand_world_landmarks=[world])


def test_repeat_corrections_can_follow_each_frame_but_failed_checks_back_off(monkeypatch):
    worker = HandTrackerThread(LatestFrameSlot(), LatestLandmarksSlot(), Event())
    hand, world = hand_at()
    hand[8] = hand[5]
    view = UprightView.around(hand, 640, 480)
    locator = IndexLocator()
    check = locator.check(hand, world, 640, 480, 0)
    retries = iter([rotated_detection(view, shift) for shift in (0, 0, 100)])
    worker._verifier = SimpleNamespace(detect=lambda img: next(retries))
    rgb = np.zeros((480, 640, 3), np.uint8)
    for seq in range(1, 5):
        frame = FrameSnapshot(rgb, seq, seq*33_000_000, 640, 480)
        monkeypatch.setattr("src.vision.tracker_thread.time.perf_counter_ns", lambda: frame.timestamp_ns)
        result = worker._second_look(frame, hand, locator, check)
        assert bool(result) == (seq <= 2)


@pytest.mark.parametrize("other_hand", (False, True))
def test_full_worker_rechecks_bad_tip_and_rejects_a_different_hand(monkeypatch, other_hand):
    stopped = Event()
    slot, results = LatestFrameSlot(), LatestLandmarksSlot()
    worker = HandTrackerThread(slot, results, stopped)
    hand, world = hand_at()
    hand[8] = SimpleNamespace(**vars(hand[5]))
    view = UprightView.around(hand, 640, 480)
    raw = np.full((480, 640, 3), 24, np.uint8)
    stamp = perf_counter_ns()
    slot.put(FrameSnapshot(raw, 1, stamp, 640, 480))
    calls = []

    def video(image, ts):
        calls.append("video")
        assert image.numpy_view()[0, 0, 0] > 24
        stopped.set()
        return SimpleNamespace(hand_landmarks=[hand], hand_world_landmarks=[world])

    def verify(image):
        calls.append("verify")
        assert image.width == image.height == view.side
        return rotated_detection(view, 80 if other_hand else 0)

    monkeypatch.setattr("src.vision.tracker_thread.time.perf_counter_ns", lambda: stamp+10_000_000)
    monkeypatch.setattr(worker, "_create_landmarker", lambda count, still=False:
                        SimpleNamespace(detect=verify, close=lambda: None) if still else
                        SimpleNamespace(detect_for_video=video, close=lambda: None))
    worker.run()
    assert worker.error is None
    reading = results.get()
    assert calls == ["video", "verify"] and reading.low_light and np.all(raw == 24)
    if other_hand:
        assert reading.tip_blocked and not reading.fingertips_norm and reading.pose_features is None
    else:
        assert reading.rechecked and not reading.tip_blocked
        assert reading.fingertips_norm[0] == pytest.approx((378/640, 220/480))
        assert reading.index_axis == pytest.approx(AIMS["right"])
