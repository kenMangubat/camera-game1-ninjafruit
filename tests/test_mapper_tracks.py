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
