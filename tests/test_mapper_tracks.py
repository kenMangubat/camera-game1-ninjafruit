"""Camera alignment, finger identity and lane boundary tests."""

from src import config
from src.vision.finger_tracks import FingerTrackManager
from src.vision.mapper import CoverCropMapper


def test_cover_crop_matches_visible_camera_region():
    mapper = CoverCropMapper(640, 480, 1280, 720)
    assert mapper.source_crop_rect() == (0, 60, 640, 360)
    assert mapper.map_normalized(0.5, 0.5) == (640, 360)
    assert mapper.map_normalized(0, 0.125) == (0, 0)
    assert mapper.map_normalized(1, 0.875) == (1280, 720)


def test_detection_order_swap_preserves_tracks_and_primary():
    manager = FingerTrackManager()
    manager.update_detections([(100, 200), (900, 200)], 0)
    left, right = manager.get_1v1_tracks()
    assert manager.get_primary_track() is left
    manager.update_detections([(880, 210), (130, 190)], 0.03)
    assert manager.get_primary_track() is left
    assert left.raw_pos == (130, 190)
    assert right.raw_pos == (880, 210)
    assert manager.get_1v1_tracks() == (left, right)


def test_reentry_after_expiry_starts_without_a_swipe():
    manager = FingerTrackManager()
    manager.update_detections([(200, 300)], 0)
    first = manager.get_primary_track()
    manager.tick(0.15)
    assert manager.get_primary_track() is None
    manager.update_detections([(1000, 300)], 0.16)
    new = manager.get_primary_track()
    assert new.track_id != first.track_id
    assert new.prev_slice_pos == new.smooth_pos == (1000, 300)
    assert new.speed_px_s == 0


def test_divider_belongs_to_right_and_clamps_both_segment_ends():
    manager = FingerTrackManager()
    manager.update_detections([(639, 200), (640, 400)], 0)
    left, right = manager.get_1v1_tracks()
    assert left.raw_pos == (639, 200)
    assert right.raw_pos == (640, 400)
    split = config.SPLIT_X
    margin = config.DIVIDER_MARGIN_PX
    assert left.get_clamped_segment(0, split - margin) == ((638, 200), (638, 200))
    assert right.get_clamped_segment(split + margin, 1280) == ((642, 400), (642, 400))


def test_single_hand_mode_strictly_ignores_second_hand():
    manager = FingerTrackManager(single_hand_mode=True)
    manager.update_detections([(250, 360)], 0.0)
    assert len(manager.tracks) == 1
    first_id = manager.get_primary_track().track_id

    # Raising a second hand simultaneously must NOT create a second track or steal focus
    manager.update_detections([(980, 300), (285, 350)], 0.033)
    assert len(manager.tracks) == 1
    primary = manager.get_primary_track()
    assert primary.track_id == first_id
    assert primary.raw_pos == (285, 350)

    # Switching to 1v1 multi-hand mode allows 2 simultaneous tracks, and switching back prunes to 1
    manager.set_single_hand_mode(False)
    manager.update_detections([(300, 350), (980, 300)], 0.066)
    assert len(manager.tracks) == 2
    manager.set_single_hand_mode(True)
    assert len(manager.tracks) == 1
    assert manager.get_primary_track().track_id == first_id


def test_fast_swipe_zero_lag_prediction_and_animated_circle_tail():
    manager = FingerTrackManager(allow_fast_solo_swipes=True, single_hand_mode=True)
    manager.update_detections([(150.0, 460.0)], 0.0)
    track = manager.get_primary_track()

    # Fast 30Hz camera jump -> alpha reaches 1.0 (zero smoothing lag behind real fingertip!)
    manager.update_detections([(540.0, 310.0)], 1 / 30)
    manager.step_all_tails(1 / 60)
    assert track.smooth_pos == (540.0, 310.0)
    assert len(track.tail_circles) >= 8

    # Intermediate 60Hz render tick predicts forward smoothly between 30Hz camera frames
    manager.tick(1 / 30 + 1 / 60, dt=1 / 60)
    assert track.display_pos[0] > 540.0
    assert track.display_pos[1] < 310.0

    # Next fast 30Hz camera jump locks right back onto exact fingertip and arcs circle tail
    manager.update_detections([(960.0, 250.0)], 2 / 30)
    manager.step_all_tails(1 / 60)
    assert track.smooth_pos == (960.0, 250.0)
    peak_orbs = len(track.tail_circles)
    assert peak_orbs >= 16

    # Circle tail orbs shrink and expire cleanly over ~0.30s
    for step in range(22):
        t = 2 / 30 + (step + 1) * (1 / 60)
        manager.update_detections([(960.0, 250.0)], t)
        manager.step_all_tails(1 / 60)
    assert len(track.tail_circles) < peak_orbs

