"""Finger track matching, speed-adaptive smoothing and 1v1 lane assignment. See ARCHITECTURE.md 6.2. (Tasks 1, 9)"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
from typing import Sequence

from src import config


@dataclass
class FingerTrack:
    track_id: int
    raw_pos: tuple[float, float]
    smooth_pos: tuple[float, float]
    prev_slice_pos: tuple[float, float]
    speed_px_s: float = 0.0
    last_seen_s: float = 0.0
    is_new: bool = True
    trail: deque[tuple[float, float, float]] = field(
        default_factory=lambda: deque(maxlen=config.BLADE_TRAIL_MAX_POINTS)
    )

    def reset_slice_segment(self) -> None:
        self.prev_slice_pos = self.smooth_pos

    def advance_slice_segment(self) -> None:
        self.prev_slice_pos = self.smooth_pos

    def get_clamped_segment(
        self, min_x: float, max_x: float
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        """Return (prev_slice_pos, smooth_pos) with x clamped inside [min_x, max_x]."""
        x1 = min(max(self.prev_slice_pos[0], min_x), max_x)
        x2 = min(max(self.smooth_pos[0], min_x), max_x)
        return ((x1, self.prev_slice_pos[1]), (x2, self.smooth_pos[1]))


class FingerTrackManager:
    """Maintains persistent finger tracks with nearest-neighbor association and adaptive smoothing."""

    def __init__(
        self,
        max_match_dist: float = config.MAX_TRACK_MATCH_DIST,
        lost_timeout_s: float = config.TRACK_LOST_TIMEOUT_S,
        trail_max_age_s: float = config.BLADE_TRAIL_MAX_AGE_S,
        allow_fast_solo_swipes: bool = False,
    ) -> None:
        self._max_match_dist = max_match_dist
        self._lost_timeout_s = lost_timeout_s
        self._trail_max_age_s = trail_max_age_s
        self._allow_fast_solo_swipes = allow_fast_solo_swipes

        self._next_id: int = 1
        self._tracks: dict[int, FingerTrack] = {}
        self._last_det_s: float | None = None

        self._primary_id: int | None = None
        self._p1_id: int | None = None
        self._p2_id: int | None = None

    @property
    def tracks(self) -> list[FingerTrack]:
        return list(self._tracks.values())

    def update_detections(
        self, screen_points: Sequence[tuple[float, float]], now_s: float
    ) -> None:
        """Associate newly detected screen-space fingertips with active tracks."""
        dt_det = (
            max(1.0 / 120.0, min(0.25, now_s - self._last_det_s))
            if self._last_det_s is not None
            else (1.0 / 30.0)
        )
        previous_det_s = self._last_det_s
        self._last_det_s = now_s
        self.tick(now_s)

        dist_scale = max(1.0, dt_det / 0.04)
        max_dist = self._max_match_dist * dist_scale

        # Build all candidate (distance, track_id, det_index) pairs and match greedily.
        pairs: list[tuple[float, int, int]] = []
        for tid, track in self._tracks.items():
            tx, ty = track.smooth_pos
            solo_swipe = (
                self._allow_fast_solo_swipes
                and len(self._tracks) == len(screen_points) == 1
                and track.last_seen_s == previous_det_s
                and dt_det <= 0.07
            )
            for idx, (px, py) in enumerate(screen_points):
                dist = math.hypot(px - tx, py - ty)
                if dist <= max_dist or solo_swipe:
                    pairs.append((dist, tid, idx))
        pairs.sort(key=lambda item: item[0])

        matched_tracks: set[int] = set()
        matched_dets: set[int] = set()

        for _, tid, idx in pairs:
            if tid in matched_tracks or idx in matched_dets:
                continue
            matched_tracks.add(tid)
            matched_dets.add(idx)

            track = self._tracks[tid]
            rx, ry = screen_points[idx]
            sx, sy = track.smooth_pos
            delta = math.hypot(rx - sx, ry - sy)
            speed = delta / dt_det

            t_blend = (speed - config.SMOOTH_SPEED_LOW) / (
                config.SMOOTH_SPEED_HIGH - config.SMOOTH_SPEED_LOW
            )
            alpha = config.SMOOTH_ALPHA_MIN + (
                config.SMOOTH_ALPHA_MAX - config.SMOOTH_ALPHA_MIN
            ) * max(0.0, min(1.0, t_blend))

            track.raw_pos = (rx, ry)
            if track.last_seen_s == previous_det_s:
                track.smooth_pos = (sx + alpha * (rx - sx), sy + alpha * (ry - sy))
            else:
                # Restart at the measured location. Smoothing from the old
                # point would create a phantom swipe on the following frame.
                track.smooth_pos = (rx, ry)
                speed = 0.0
                track.reset_slice_segment()
                track.trail.clear()
            track.speed_px_s = speed
            track.last_seen_s = now_s
            track.is_new = False
            track.trail.append((*track.smooth_pos, now_s))

        # Unmatched detections spawn fresh tracks with zero-length initial slice segment.
        for idx, (rx, ry) in enumerate(screen_points):
            if idx in matched_dets:
                continue
            tid = self._next_id
            self._next_id += 1
            track = FingerTrack(
                track_id=tid,
                raw_pos=(rx, ry),
                smooth_pos=(rx, ry),
                prev_slice_pos=(rx, ry),
                speed_px_s=0.0,
                last_seen_s=now_s,
                is_new=True,
            )
            track.trail.append((rx, ry, now_s))
            self._tracks[tid] = track

        # Coasting tracks do not fabricate motion between missing detections.
        for tid, track in self._tracks.items():
            if tid not in matched_tracks and not track.is_new:
                track.speed_px_s *= 0.5

    def tick(self, now_s: float) -> None:
        """Expire stale tracks and age out old blade trail points (call once per 60 FPS tick)."""
        expired = [
            tid
            for tid, track in self._tracks.items()
            if (now_s - track.last_seen_s) > self._lost_timeout_s
        ]
        for tid in expired:
            del self._tracks[tid]

        if self._primary_id not in self._tracks:
            self._primary_id = None
        if self._p1_id not in self._tracks:
            self._p1_id = None
        if self._p2_id not in self._tracks:
            self._p2_id = None

        cutoff = now_s - self._trail_max_age_s
        for track in self._tracks.values():
            while len(track.trail) > 1 and track.trail[0][2] < cutoff:
                track.trail.popleft()

    def get_primary_track(self) -> FingerTrack | None:
        """Return sticky primary finger track for single-player and global menus."""
        if self._primary_id is not None and self._primary_id in self._tracks:
            return self._tracks[self._primary_id]
        if not self._tracks:
            self._primary_id = None
            return None
        chosen = min(self._tracks.values(), key=lambda t: t.track_id)
        self._primary_id = chosen.track_id
        return chosen

    def get_1v1_tracks(
        self, split_x: float = config.SPLIT_X
    ) -> tuple[FingerTrack | None, FingerTrack | None]:
        """Return (p1_track, p2_track), locking at most one track per side of split_x."""
        left_candidates = [t for t in self._tracks.values() if t.smooth_pos[0] < split_x]
        right_candidates = [t for t in self._tracks.values() if t.smooth_pos[0] >= split_x]

        p1: FingerTrack | None = None
        if self._p1_id is not None:
            cand = self._tracks.get(self._p1_id)
            if cand is not None and cand.smooth_pos[0] < split_x:
                p1 = cand
            else:
                self._p1_id = None
        if p1 is None and left_candidates:
            # Prefer highest finger (smallest y) or earliest track if none locked yet.
            p1 = min(left_candidates, key=lambda t: (t.smooth_pos[1], t.track_id))
            self._p1_id = p1.track_id

        p2: FingerTrack | None = None
        if self._p2_id is not None:
            cand = self._tracks.get(self._p2_id)
            if cand is not None and cand.smooth_pos[0] >= split_x:
                p2 = cand
            else:
                self._p2_id = None
        if p2 is None and right_candidates:
            p2 = min(right_candidates, key=lambda t: (t.smooth_pos[1], t.track_id))
            self._p2_id = p2.track_id

        return (p1, p2)

    def advance_all_slice_segments(self) -> None:
        for track in self._tracks.values():
            track.advance_slice_segment()

    def reset_all_slice_segments(self) -> None:
        for track in self._tracks.values():
            track.reset_slice_segment()
