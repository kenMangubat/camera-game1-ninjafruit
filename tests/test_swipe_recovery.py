"""Regression checks for the real tracker dropout path, without a webcam."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.app import GameApp
from src.core.entities import Fruit
from src.vision.camera_thread import FrameSnapshot
from src.vision.finger_tracks import FingerTrackManager
from src.vision.index_pose import EXAMPLES, JOINTS, IndexPoseModel
from src.vision.personalization import FingerProfile
from src.vision.swipe_recovery import SwipeRecovery
from src.vision.tracker_thread import LandmarksSnapshot


def test_pose_model_rotation_depth_fallback_and_calibration():
    model = IndexPoseModel()
    for label, points in EXAMPLES:
        rotated = [(-y / 5, x / 5) for x, y in points]
        assert model.extended(rotated, ()) == label
        assert model.extended(points, [(x, 0, y) for x, y in rotated]) == label
    assert not model.extended([(0, 0)] * 7, ())
    # A new, differently proportioned finger with no usable depth estimate.
    straight = [(0, 0), (0, -80), (0, -120), (0, -150), (0, -178), (40, -80), (80, -70)]
    center = model.centers[True]
    assert model.extended(straight, EXAMPLES[-1][1], calibrating=True)
    assert model.centers[True] != center
    assert model.counts[True] == 4
    assert not model.extended(EXAMPLES[-1][1], (), calibrating=True)
    assert model.counts[True] == 4


def _frame(xs, ms, blur=1):
    rgb = np.full((480, 640, 3), 35, dtype=np.uint8)
    for x in xs:
        cv2.line(rgb, (x, 140), (x, 245), (222, 155, 93), 23)
        cv2.ellipse(rgb, (x, 146), (7, 11), 0, 0, 360, (244, 202, 168), -1)
        cv2.line(rgb, (x-8, 165), (x+8, 165), (130, 87, 51), 2)
    return FrameSnapshot(cv2.blur(rgb, (blur, 1)), ms, ms * 1_000_000, 640, 480)


def _landmarks():
    landmarks = [SimpleNamespace(x=0, y=0)] * 21
    for i, (x, y) in zip(JOINTS, [(180, 325), (180, 230), (180, 185),
                                  (180, 160), (180, 130), (212, 220), (260, 240)]):
        landmarks[i] = SimpleNamespace(x=x / 640, y=y / 480)
    return landmarks


def test_match_large_blurred_motion_but_reject_ambiguity_and_expiry():
    recovery = SwipeRecovery()
    recovery.observe(_frame([180], 0), _landmarks(), (), True)
    assert recovery.pose.counts[True] == 4
    assert recovery.locate(_frame([370], 33, blur=11)) == pytest.approx((370/640, 130/480), abs=0.005)
    assert recovery.locate(_frame([270, 440], 66)) is None
    assert recovery.locate(_frame([], 99)) is None
    assert recovery.locate(_frame([400], 250)) is None
    assert recovery.anchor is None


@pytest.mark.parametrize("motion,expected", [
    ([225, 270, 330, 390, 440], 10),
    ([None] * 5, 0),
    ([390, 390, 390, 390, 390], 0),
])
def test_personal_profile_recovers_only_supported_400ms_crossings(game, motion, expected):
    model = IndexPoseModel()
    profile = FingerProfile(model.centers[True], model.centers[False], 0.3, 0.4, 0.18, 0.10)
    recovery = SwipeRecovery(profile)
    game.apply_profile(profile)
    game.change_state("play_sp")
    sp = game.active_state
    sp.calibration_gate.skip()
    sp.arena.spawner.until_wave = 99
    sp.arena.targets = [Fruit((660, 140), (0, 0), kind="melon", gravity=0)]
    for i, x in enumerate([180, *motion, 480]):
        frame = _frame([] if x is None else [x], 1000 + i * 67, blur=7)
        visible = i in (0, 6)
        if visible:
            hand = _landmarks()
            for j in JOINTS:
                hand[j].x += (x - 180) / 640
            recovery.observe(frame, hand, (), False)
        else:
            recovery.locate(frame)
        tips = ((x / 640, 130 / 480),) if visible else ()
        snap = LandmarksSnapshot(tips, i+1, i+1, frame.timestamp_ns, 640, 480,
                                 confirmed_from_ns=recovery.confirmed_from_ns if visible else None)
        game._landmarks_slot.put(snap)
        game.step(0.05, frame.timestamp_ns * 1e-9)
        if i < 6:
            assert sp.arena.score == 0
    assert sp.arena.score == expected


def test_recovered_frames_never_drive_buttons_or_move_cut_endpoints():
    manager = FingerTrackManager(single_hand_mode=True)
    manager.update_detections([(100, 310)], 0)
    track = manager.get_primary_track()
    manager.update_detections([], 0.033, recovery_point=(335, 310))
    assert track.display_pos == (335, 310)
    assert track.dwell_pos is None
    assert track.smooth_pos == track.prev_slice_pos == (100, 310)
    manager.advance_all_slice_segments()
    manager.update_detections([(550, 310)], 0.066)
    assert track.prev_slice_pos == (100, 310)
    assert track.dwell_pos == (550, 310)
    assert track.speed_px_s == pytest.approx(450 / 0.066)


def test_velocity_uses_capture_time_and_visual_grace_expires():
    manager = FingerTrackManager(single_hand_mode=True)
    manager.update_detections([(100, 310)], 1.0, sample_s=0.1)
    manager.update_detections([(250, 310)], 1.016, sample_s=0.15)
    track = manager.get_primary_track()
    assert track.speed_px_s == pytest.approx(3000)
    manager.update_detections([], 1.05, sample_s=0.18)
    manager.tick(1.2, dt=1 / 60)
    assert manager.get_primary_track() is track
    assert track.dwell_pos is None
    manager.tick(1.25, dt=1 / 60)
    assert manager.get_primary_track() is None


def test_fast_60fps_swipe_bridges_one_missed_reading():
    manager = FingerTrackManager(single_hand_mode=True)
    for index, x in enumerate((50, 300, None, 1050)):
        manager.advance_all_slice_segments()
        manager.update_detections([(x, 360)] if x else [], index / 60)
    track = manager.get_primary_track()
    assert track.speed_px_s == pytest.approx(22500)
    assert track.prev_slice_pos == (300, 360)
    assert track.smooth_pos == (1050, 360)


@pytest.fixture
def game(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    app = GameApp(start_vision=False, start_audio=False, start_fullscreen=False)
    try:
        app.start()
        yield app
    finally:
        app.shutdown()


def test_play_and_menu_tolerate_one_in_three_lost_samples(game):
    for source, destination in (("menu", "play_sp"), ("play_sp", "menu")):
        state = game.active_state
        button = state.buttons[0] if source == "menu" else state.menu_button
        for i in range(150):
            now = (i / 60) + (3 if source == "play_sp" else 0)
            pos = button.rect.centerx, button.rect.top + (-9 if i % 4 == 3 else 12)
            game.track_manager.update_detections([pos] if i % 3 else [], now)
            state.update(1/60, now, True)
            game.track_manager.advance_all_slice_segments()
            if game.active_state_name == destination:
                break
        assert game.active_state_name == destination


def test_missing_readings_cannot_finish_a_hold(game):
    button = game.active_state.buttons[0]
    button.reset(warmup_s=0)
    button.update_camera(button.rect.center, 0.98)
    for _ in range(3):
        assert not button.update_camera(None, 0.05)
        assert button.progress == pytest.approx(0.98)
    for _ in range(15):
        assert not button.update_camera(None, 0.05)
    assert button.progress == 0


def _put_sample(game, i, x):
    tips = () if x is None else ((x / 1280, 0.5),)
    game._landmarks_slot.put(LandmarksSnapshot(tips, i, i, int(i * 1e9 / 60), 640, 480))


def test_out_and_back_swipe_between_draws_is_not_discarded(game):
    game.change_state("play_sp")
    sp = game.active_state
    sp.calibration_gate.skip()
    sp.arena.spawner.until_wave = 99
    sp.arena.targets = [Fruit((650, 360), (0, 0), kind="melon", gravity=0)]
    _put_sample(game, 1, 100)
    game.step(1/60, 1/60)
    _put_sample(game, 2, 950)
    _put_sample(game, 3, 100)
    game.step(2/60, 3/60)
    assert sp.arena.score == 10
    assert game.track_manager.get_primary_track().smooth_pos == (100, 360)
    game.step(1/60, 4/60)
    assert not game.frame_swipes


def test_tracking_loss_does_not_pause_single_player_and_reacquires_immediately(game):
    game.change_state("play_sp")
    sp = game.active_state
    sp.calibration_gate.skip()
    sp.arena.spawner.until_wave = 99
    _put_sample(game, 1, 200)
    game.step(1 / 60, 1 / 60)
    falling = Fruit((470, 756), (0, 590), kind="kiwi")
    sp.arena.targets = [falling]
    before = sp.arena.spawner.elapsed_s
    for i in range(2, 22):
        _put_sample(game, i, None)
        game.step(1 / 60, i / 60)
    # Gameplay continues freely without pausing when no finger is detected.
    assert sp.arena.spawner.elapsed_s > before
    assert not sp.arena.targets
    assert sp.arena.lives == 2

    # Putting the finger back anywhere on screen captures it immediately with zero phantom cut.
    sp.arena.targets = [Fruit((600, 360), (0, 0), kind="melon", gravity=0)]
    _put_sample(game, 22, 940)
    game.step(1 / 60, 22 / 60)
    track = game.track_manager.get_primary_track()
    assert track is not None
    assert track.observed
    assert track.dwell_pos == (940, 360)
    assert sp.arena.score == 0

    # Moving across the fruit on the very next frame slices immediately.
    _put_sample(game, 23, 520)
    game.step(1 / 60, 23 / 60)
    assert sp.arena.score == 10


def test_single_hand_reacquires_immediately_when_unmatched_stale_track_exists():
    manager = FingerTrackManager(single_hand_mode=True)
    manager._recovery_s = 0.35
    manager.update_detections([(100, 360)], 0.0)
    manager.advance_all_slice_segments()
    manager.update_detections([], 0.05)
    # Re-enter far away after display grace (0.22s) but before recovery timeout (0.35s).
    manager.update_detections([(1180, 360)], 0.25)
    track = manager.get_primary_track()
    assert track is not None
    assert track.observed
    assert track.prev_slice_pos == track.smooth_pos == (1180, 360)
    assert track.speed_px_s == 0.0


@pytest.mark.parametrize("end, time", [((80, 320), 0.099), ((300, 630), 0.099),
                                        ((600, 320), 0.16)])
def test_do_not_cut_after_reversal_unrelated_hand_or_timeout(end, time):
    manager = FingerTrackManager(single_hand_mode=True)
    manager.update_detections([(100, 320)], 0)
    manager.update_detections([(280, 320)], 0.033)
    manager.advance_all_slice_segments()
    manager.update_detections([], 0.066)
    manager.update_detections([end], time)
    track = manager.get_primary_track()
    assert track.prev_slice_pos == track.smooth_pos == end
    assert track.speed_px_s == 0


def test_swipe_cuts_only_when_confirmed_after_two_missing_frames(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    app = GameApp(start_vision=False, start_audio=False, start_fullscreen=False,
                  initial_state="play_sp")
    try:
        app.start()
        app.show_debug_fps = True
        sp = app.active_state
        sp.calibration_gate.skip()
        sp.arena.spawner.until_wave = 99
        # Beyond the predicted trail, so only the confirmed swipe can reach it.
        sp.arena.targets = [Fruit((600, 360), (0, 0), kind="melon", gravity=0)]
        for i, x in enumerate([100, 270, None, None, 780], 1):
            now = i / 30
            tips = ((x / 1280, 0.5),) if x else ()
            app._landmarks_slot.put(LandmarksSnapshot(tips, i, i, int(now * 1e9), 640, 480))
            app.step(1 / 30, now)
            if x is None:
                track = app.track_manager.get_primary_track()
                assert track.display_pos[0] > 270
                assert track.smooth_pos == (270, 360)
                assert sp.arena.score == 0
        assert sp.arena.score == 10
        assert sp.arena.fruits_sliced == 1
    finally:
        app.shutdown()
