"""Finger track matching, zero-lag fast-swipe smoothing, 60Hz display prediction & circle tail."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math
from typing import TYPE_CHECKING, Sequence

from src import config
from src.vision.distance import far_alpha

if TYPE_CHECKING:
    from src.vision.personalization import FingerProfile


def smoothing_alpha(speed: float, hold_alpha: float, low: float) -> float:
    """Blend from the stationary filter to full-speed motion."""
    blend = (speed - low) / max(60.0, config.SMOOTH_SPEED_HIGH - low)
    return hold_alpha + (config.SMOOTH_ALPHA_MAX - hold_alpha) * max(0.0, min(1.0, blend))


def turning(vx: float, vy: float, dx: float, dy: float, dt: float) -> bool:
    """Compare prior filtered velocity with the latest measured velocity."""
    old, new = math.hypot(vx, vy), math.hypot(dx, dy)
    # The same arc changes direction less per frame on a faster camera.
    # Reject stationary jitter and reversals beyond about 100 degrees.
    if min(old, new) < 150:
        return False
    angle = max(0.015, min(0.16, 1.1 * dt))
    return -0.17 * old * new < vx*dx + vy*dy < math.cos(angle) * old * new


TrailSegment = tuple[tuple[float, float], tuple[float, float], float]


def blade_body_radius(strength: float) -> float:
    """Half-thickness of the solid blade. Drawing and cutting share this shape."""
    return 1.0 + config.BLADE_BODY_RADIUS * strength


@dataclass
class TailCircle:
    """Single animated glowing circle node left along a finger's movement trajectory."""

    x: float
    y: float
    vx: float
    vy: float
    base_radius: float
    age: float = 0.0
    lifetime: float = config.TAIL_CIRCLE_LIFETIME_S


@dataclass
class FingerTrack:
    track_id: int
    raw_pos: tuple[float, float]
    smooth_pos: tuple[float, float]
    prev_slice_pos: tuple[float, float]
    display_pos: tuple[float, float] | None = None
    velocity: tuple[float, float] = (0.0, 0.0)
    speed_px_s: float = 0.0
    last_seen_s: float = 0.0
    is_new: bool = True
    observed: bool = True
    turning: bool = False
    palm_size: float | None = None
    far: bool = False
    steady: bool = False
    raw_step: tuple[float, float] = (0., 0.)
    duel_side: int | None = None
    recovery_pos: tuple[float, float] | None = None
    tip_blocked: bool = False
    last_sample_s: float = 0.0
    latency_s: float = 0.0  # camera-to-game delay of the latest reading
    trail: deque[tuple[float, float, float]] = field(
        default_factory=lambda: deque(maxlen=config.BLADE_TRAIL_MAX_POINTS)
    )
    tail_circles: deque[TailCircle] = field(
        default_factory=lambda: deque(maxlen=config.MAX_TAIL_CIRCLES)
    )
    _last_tail_emit_pos: tuple[float, float] | None = field(default=None, repr=False)
    _prev_tail_dir_pos: tuple[float, float] | None = field(default=None, repr=False)
    _idle_pulse_timer: float = field(default=0.0, repr=False)

    def __post_init__(self) -> None:
        if self.display_pos is None:
            self.display_pos = self.smooth_pos
        if self._last_tail_emit_pos is None:
            self._last_tail_emit_pos = self.display_pos

    def reset_slice_segment(self) -> None:
        self.turning = False
        self.steady = False
        self.raw_step = (0., 0.)
        self.prev_slice_pos = self.smooth_pos
        self.velocity = (0.0, 0.0)
        self.speed_px_s = 0.0
        self.recovery_pos = None

    @property
    def dwell_pos(self) -> tuple[float, float] | None:
        """Only a measured position can operate buttons or answer questions."""
        return self.smooth_pos if self.observed else None

    def follows_motion(self, end: tuple[float, float], elapsed: float) -> bool:
        """Check direction and speed against the last measured movement."""
        if elapsed <= 0 or self.tip_blocked:
            return False
        dx, dy = end[0] - self.smooth_pos[0], end[1] - self.smooth_pos[1]
        length = math.hypot(dx, dy)
        speed = length / elapsed
        if not config.SWIPE_MIN_SPEED <= speed <= config.SWIPE_MAX_RECOVERY_SPEED:
            return False
        vx, vy = self.velocity
        if (self.speed_px_s >= config.SWIPE_MIN_SPEED and speed <= 3.5 * self.speed_px_s
                and dx * vx + dy * vy > 0.85 * length * math.hypot(vx, vy)):
            return True
        # A swipe can start on the very frame that blurred. Require independent
        # visual evidence of motion along the segment in that case.
        if self.recovery_pos is None:
            return False
        mx = self.recovery_pos[0] - self.smooth_pos[0]
        my = self.recovery_pos[1] - self.smooth_pos[1]
        along = (dx * mx + dy * my) / length
        across = abs(dx * my - dy * mx) / length
        return 20 < along <= length and across < min(35, along * 0.35)

    def predict_gap(self, elapsed: float) -> None:
        """Move only the cursor, leaving collision endpoints and trail untouched."""
        if elapsed > config.SWIPE_DISPLAY_GRACE_S:
            return
        x, y = self.smooth_pos
        if self.recovery_pos is not None:
            x, y = self.recovery_pos
        elif self.speed_px_s >= config.SWIPE_MIN_SPEED:
            vx, vy = self.velocity
            lead = min(elapsed, config.SWIPE_MAX_LEAD_PX / max(1, math.hypot(vx, vy)))
            x += vx * lead
            y += vy * lead
        self.display_pos = (max(0, min(config.SCREEN_WIDTH, x)), max(0, min(config.SCREEN_HEIGHT, y)))

    def lead_display(self, elapsed: float, lead: float) -> None:
        """Draw the blade where the finger should be now, not where the camera saw it.

        The reading was already latency_s old on arrival, so include that delay.
        """
        x, y = self.smooth_pos
        if not self.steady and self.speed_px_s > 95.0:
            dx, dy = (v * lead * (self.latency_s + elapsed) for v in self.velocity)
            reach = math.hypot(dx, dy)
            scale = min(1.0, config.SWIPE_MAX_LEAD_PX / reach) if reach else 0.0
            x += dx * scale
            y += dy * scale
        self.display_pos = (max(0.0, min(float(config.SCREEN_WIDTH), x)),
                            max(0.0, min(float(config.SCREEN_HEIGHT), y)))

    def blade_path(self) -> list[tuple[tuple[float, float], float]]:
        """Visible blade from tail to fingertip as (point, strength from 0 to 1)."""
        nodes: list[tuple[tuple[float, float], float]] = []
        for orb in self.tail_circles:
            if orb.base_radius <= 12.0 and abs(orb.vx) < 1e-3:
                continue  # idle halo
            life = 1.0 - orb.age / max(orb.lifetime, 1e-4)
            if life > 0.02 and (not nodes or nodes[-1][0] != (orb.x, orb.y)):
                nodes.append(((orb.x, orb.y), life))
        head = self.display_pos if self.observed else self._last_tail_emit_pos
        head = head or self.smooth_pos
        if nodes and nodes[-1][0] == head:
            nodes.pop()
        nodes.append((head, 1.0))
        last = max(1, len(nodes) - 1)
        return [(point, i / last * life) for i, (point, life) in enumerate(nodes)]

    def trail_segments(self) -> list[TrailSegment]:
        """Pieces of the visible blade that can cut fruit, with their thickness."""
        if self.tip_blocked:
            return []
        path = self.blade_path()
        pairs = list(zip(path, path[1:]))
        if sum(math.dist(a, b) for (a, _), (b, _) in pairs) < config.BLADE_TRAIL_MIN_LENGTH_PX:
            return []
        return [(a, b, blade_body_radius((f + g) / 2))
                for (a, f), (b, g) in pairs if (f + g) / 2 > 0.03 and a != b]

    def advance_slice_segment(self) -> None:
        self.prev_slice_pos = self.smooth_pos

    def get_clamped_segment(
        self, min_x: float, max_x: float
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        """Return (prev_slice_pos, smooth_pos) with x clamped inside [min_x, max_x]."""
        x1 = min(max(self.prev_slice_pos[0], min_x), max_x)
        x2 = min(max(self.smooth_pos[0], min_x), max_x)
        return ((x1, self.prev_slice_pos[1]), (x2, self.smooth_pos[1]))

    def emit_tail_along_move(
        self,
        new_pos: tuple[float, float],
        dt: float,
    ) -> None:
        """Spawn smoothly curved animated circle-tail orbs along the path to new_pos."""
        p_end = new_pos
        p_start = self._last_tail_emit_pos or p_end
        dx = p_end[0] - p_start[0]
        dy = p_end[1] - p_start[1]
        dist = math.hypot(dx, dy)
        spacing = config.TAIL_CIRCLE_SPACING_PX

        if dist >= spacing * 0.55:
            # Quadratic curve control point from prior motion direction so fast curved slashes arc smoothly
            p_prev = self._prev_tail_dir_pos
            if p_prev is not None:
                prev_dx = p_start[0] - p_prev[0]
                prev_dy = p_start[1] - p_prev[1]
                prev_len = math.hypot(prev_dx, prev_dy)
                if prev_len > 1e-3:
                    tangent_scale = min(dist * 0.35, prev_len * 0.45)
                    ctrl_x = p_start[0] + (prev_dx / prev_len) * tangent_scale + dx * 0.25
                    ctrl_y = p_start[1] + (prev_dy / prev_len) * tangent_scale + dy * 0.25
                else:
                    ctrl_x = (p_start[0] + p_end[0]) * 0.5
                    ctrl_y = (p_start[1] + p_end[1]) * 0.5
            else:
                ctrl_x = (p_start[0] + p_end[0]) * 0.5
                ctrl_y = (p_start[1] + p_end[1]) * 0.5

            steps = max(1, min(28, int(dist / spacing)))
            drift_vx = (dx / max(dt, 1 / 120.0)) * 0.045
            drift_vy = (dy / max(dt, 1 / 120.0)) * 0.045
            drift_mag = math.hypot(drift_vx, drift_vy)
            if drift_mag > 110.0:
                scale = 110.0 / drift_mag
                drift_vx *= scale
                drift_vy *= scale

            speed_boost = min(4.0, dist / 45.0)
            for i in range(1, steps + 1):
                u = i / steps
                inv = 1.0 - u
                bx = inv * inv * p_start[0] + 2.0 * inv * u * ctrl_x + u * u * p_end[0]
                by = inv * inv * p_start[1] + 2.0 * inv * u * ctrl_y + u * u * p_end[1]
                # Earlier nodes along this frame's swipe start slightly older for a seamless taper
                initial_age = (1.0 - u) * min(dt, 0.04)
                self.tail_circles.append(
                    TailCircle(
                        x=bx,
                        y=by,
                        vx=drift_vx,
                        vy=drift_vy,
                        base_radius=13.5 + speed_boost,
                        age=initial_age,
                    )
                )
            self._prev_tail_dir_pos = p_start
            self._last_tail_emit_pos = p_end
            self._idle_pulse_timer = 0.0
        elif dt > 0.0:
            # Gentle breathing halo orb when holding steady
            self._idle_pulse_timer += dt
            if self._idle_pulse_timer >= 0.065:
                self._idle_pulse_timer = 0.0
                self.tail_circles.append(
                    TailCircle(
                        x=p_end[0],
                        y=p_end[1],
                        vx=0.0,
                        vy=-10.0,
                        base_radius=11.5,
                        age=0.0,
                    )
                )

    def step_tail_animation(self, dt: float) -> None:
        if dt <= 0.0 or not self.tail_circles:
            return
        alive: list[TailCircle] = []
        for orb in self.tail_circles:
            orb.age += dt
            if orb.age < orb.lifetime:
                orb.x += orb.vx * dt
                orb.y += orb.vy * dt
                orb.vx *= 0.90
                orb.vy *= 0.90
                alive.append(orb)
        self.tail_circles.clear()
        self.tail_circles.extend(alive)


class FingerTrackManager:
    """Maintains persistent finger tracks with zero-lag fast-swipe tracking & 60Hz prediction."""

    def __init__(
        self,
        max_match_dist: float = config.MAX_TRACK_MATCH_DIST,
        lost_timeout_s: float = config.TRACK_LOST_TIMEOUT_S,
        trail_max_age_s: float = config.BLADE_TRAIL_MAX_AGE_S,
        allow_fast_solo_swipes: bool = False,
        single_hand_mode: bool = False,
    ) -> None:
        self._max_match_dist = max_match_dist
        self._lost_timeout_s = lost_timeout_s
        self._trail_max_age_s = trail_max_age_s
        self._allow_fast_solo_swipes = allow_fast_solo_swipes
        self._single_hand_mode = single_hand_mode

        self._next_id: int = 1
        self._tracks: dict[int, FingerTrack] = {}
        self._last_det_s: float | None = None
        self._smooth_speed_low: float = config.SMOOTH_SPEED_LOW
        self.set_profile(None)

        self._primary_id: int | None = None
        self._p1_id: int | None = None
        self._p2_id: int | None = None

    def set_profile(self, profile: FingerProfile | None) -> None:
        self._hold_alpha = profile.hold_alpha if profile else config.SMOOTH_ALPHA_MIN
        self._lead = profile.lead if profile else 0.58
        self._curve_lead = profile.curve_lead if profile and profile.curve_lead is not None else self._lead
        self._recovery_s = profile.recovery_s if profile else config.SWIPE_RECOVERY_S
        self.freshness_s = profile.freshness_s if profile else 0.05
        self._far_threshold = profile.far_threshold if profile else None
        self._far_radius = profile.far_radius if profile else None

    @property
    def smooth_speed_low(self) -> float:
        return self._smooth_speed_low

    def apply_calibrated_noise_floor(self, resting_speed_px_s: float) -> None:
        """Tune low-speed jitter deadband from measured 5-second calibration samples."""
        tuned = max(50.0, min(135.0, resting_speed_px_s * 1.35 + 35.0))
        self._smooth_speed_low = tuned

    @property
    def single_hand_mode(self) -> bool:
        return self._single_hand_mode

    def set_single_hand_mode(self, enabled: bool) -> None:
        """When True (Menu & Single-Player), lock strictly to at most ONE hand/finger."""
        self._single_hand_mode = bool(enabled)
        if self._single_hand_mode and len(self._tracks) > 1:
            primary = self.get_primary_track()
            if primary is not None:
                self._tracks = {primary.track_id: primary}
                self._primary_id = primary.track_id

    @property
    def tracks(self) -> list[FingerTrack]:
        if self._single_hand_mode:
            primary = self.get_primary_track()
            return [primary] if primary is not None else []
        return list(self._tracks.values())

    def _select_single_hand_point(
        self, screen_points: Sequence[tuple[float, float]]
    ) -> list[tuple[float, float]]:
        """In single-hand mode, pick only the point closest to the locked primary track (or first)."""
        if not screen_points:
            return []
        if len(screen_points) == 1:
            return [screen_points[0]]
        primary = self.get_primary_track()
        if primary is not None:
            px, py = primary.smooth_pos
            closest = min(screen_points, key=lambda pt: math.hypot(pt[0] - px, pt[1] - py))
            return [closest]
        return [screen_points[0]]

    def update_detections(
        self, screen_points: Sequence[tuple[float, float]], now_s: float,
        *, sample_s: float | None = None, recovery_point: tuple[float, float] | None = None,
        palm_size: float | None = None, tip_blocked: bool = False,
        preview_point: tuple[float, float] | None = None,
    ) -> None:
        """Associate newly detected screen-space fingertips with active tracks."""
        # Measure velocity on the capture clock. Keep UI lifetime on the render
        # clock so inference and display scheduling jitter cannot inflate speed.
        if sample_s is None:
            sample_s = now_s
        if self._single_hand_mode:
            screen_points = self._select_single_hand_point(screen_points)

        dt_det = (
            max(1.0 / 120.0, min(0.25, now_s - self._last_det_s))
            if self._last_det_s is not None
            else (1.0 / 30.0)
        )
        previous_det_s = self._last_det_s
        self._last_det_s = now_s
        self.tick(now_s)

        dist_scale = max(1.0, dt_det / 0.035)
        max_dist = self._max_match_dist * dist_scale

        pairs: list[tuple[bool, float, int, int]] = []
        for tid, track in self._tracks.items():
            tx, ty = track.smooth_pos
            solo_swipe = (
                (self._allow_fast_solo_swipes or self._single_hand_mode)
                and len(self._tracks) == len(screen_points) == 1
                and now_s - track.last_seen_s <= config.SWIPE_DISPLAY_GRACE_S
            )
            for idx, (px, py) in enumerate(screen_points):
                dist = math.hypot(px - tx, py - ty)
                if dist <= max_dist or solo_swipe:
                    # Parallel fast swipes can put P1's new tip closer to P2's
                    # previous position. Prefer a match inside the assigned lane.
                    crossed = (not self._single_hand_mode and track.duel_side is not None
                               and track.duel_side != int(px >= config.SPLIT_X))
                    pairs.append((crossed, dist, tid, idx))
        pairs.sort()

        matched_tracks: set[int] = set()
        matched_dets: set[int] = set()

        for _, _, tid, idx in pairs:
            if tid in matched_tracks or idx in matched_dets:
                continue
            matched_tracks.add(tid)
            matched_dets.add(idx)

            track = self._tracks[tid]
            rx, ry = screen_points[idx]
            sx, sy = track.smooth_pos
            delta = math.hypot(rx - sx, ry - sy)
            elapsed = max(1 / 120, sample_s - track.last_sample_s)
            speed = delta / elapsed

            # Smooth the scale estimate, never the timing of a fast swipe.
            # Hysteresis keeps a rotating wrist from continually switching modes.
            if self._single_hand_mode and self._far_threshold and palm_size:
                track.palm_size = .7 * (track.palm_size or palm_size) + .3 * palm_size
                threshold = self._far_threshold * (1.04 if track.far else 1.0)
                track.far = track.palm_size <= threshold
            else:
                track.palm_size = None
                track.far = False
            if track.far:
                movement = rx - track.raw_pos[0], ry - track.raw_pos[1]
                alpha = far_alpha(delta, self._far_radius, track.raw_step, movement)
                track.raw_step = movement
            else:
                alpha = smoothing_alpha(speed, self._hold_alpha, self._smooth_speed_low)
                track.raw_step = (0., 0.)
            track.steady = track.far and alpha < 1.

            track.raw_pos = (rx, ry)
            continuous = track.observed and track.last_seen_s == previous_det_s
            recent = max(elapsed, now_s - track.last_seen_s) <= self._recovery_s
            matched_motion = self._single_hand_mode and track.follows_motion((rx, ry), elapsed)
            if recent and (continuous or matched_motion):
                new_sx = sx + alpha * (rx - sx)
                new_sy = sy + alpha * (ry - sy)
                vx = (new_sx - sx) / elapsed
                vy = (new_sy - sy) / elapsed
                track.turning = turning(*track.velocity, vx, vy, elapsed)
                track.velocity = (
                    0.30 * track.velocity[0] + 0.70 * vx,
                    0.30 * track.velocity[1] + 0.70 * vy,
                )
                track.smooth_pos = (new_sx, new_sy)
                latency = now_s - sample_s
                track.latency_s = latency if 0 <= latency <= config.MAX_SAMPLE_LATENCY_S else 0.0
                track.speed_px_s = speed
                track.lead_display(0.0, self._curve_lead if track.turning else self._lead)
                track.emit_tail_along_move(track.display_pos, dt_det)
            else:
                # Re-acquired after missed frame(s): snap cleanly without phantom swipe
                track.smooth_pos = (rx, ry)
                track.display_pos = (rx, ry)
                track.velocity = (0.0, 0.0)
                speed = 0.0
                track.reset_slice_segment()
                track.trail.clear()
                track.tail_circles.clear()
                track._last_tail_emit_pos = (rx, ry)
                track._prev_tail_dir_pos = None

            track.speed_px_s = speed * alpha if track.far else speed
            track.observed = True
            track.tip_blocked = False
            track.recovery_pos = None
            track.last_seen_s = now_s
            track.last_sample_s = sample_s
            track.is_new = False
            track.trail.append((*track.smooth_pos, now_s))

        # Unmatched detections spawn fresh tracks. In single-hand mode, never allow
        # a second simultaneous hand, but DO immediately replace a stale unobserved track
        # when the player puts their finger back into view anywhere on screen.
        for idx, (rx, ry) in enumerate(screen_points):
            if idx in matched_dets:
                continue
            if self._single_hand_mode and self._tracks:
                if matched_tracks:
                    continue
                self._tracks.clear()
                self._primary_id = None
            tid = self._next_id
            self._next_id += 1
            track = FingerTrack(
                track_id=tid,
                raw_pos=(rx, ry),
                smooth_pos=(rx, ry),
                prev_slice_pos=(rx, ry),
                display_pos=(rx, ry),
                velocity=(0.0, 0.0),
                speed_px_s=0.0,
                last_seen_s=now_s,
                last_sample_s=sample_s,
                is_new=True,
            )
            track.trail.append((rx, ry, now_s))
            track.tail_circles.append(
                TailCircle(x=rx, y=ry, vx=0.0, vy=0.0, base_radius=13.0, age=0.0)
            )
            self._tracks[tid] = track

        for track in self._tracks.values():
            if track.last_seen_s == now_s:
                continue
            track.observed = False
            if self._single_hand_mode:
                elapsed = sample_s - track.last_sample_s
                if tip_blocked:
                    track.tip_blocked = True
                    track.reset_slice_segment()
                    track.recovery_pos = preview_point
                if track.tip_blocked:
                    track.predict_gap(elapsed)
                    continue
                if recovery_point is not None:
                    delta = math.dist(track.smooth_pos, recovery_point)
                    # Reject remote lookalikes and reversals inconsistent with a fast swipe.
                    if (delta <= max(48, config.SWIPE_MAX_RECOVERY_SPEED * elapsed) and
                            (track.speed_px_s < config.SWIPE_MIN_SPEED
                             or track.follows_motion(recovery_point, elapsed))):
                        track.recovery_pos = recovery_point
                track.predict_gap(elapsed)

    def tick(self, now_s: float, dt: float = 0.0) -> None:
        """Expire stale tracks, advance 60Hz display prediction & animate circle tail orbs."""
        expired = []
        for tid, track in self._tracks.items():
            timeout = max(self._lost_timeout_s, self._recovery_s) if self._single_hand_mode else self._lost_timeout_s
            if self._single_hand_mode and track.speed_px_s >= config.SWIPE_MIN_SPEED:
                # Keep the blade visible longer than the interval allowed for cutting.
                timeout = max(timeout, config.SWIPE_DISPLAY_GRACE_S)
            if now_s - track.last_seen_s > timeout:
                expired.append(tid)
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

            if dt > 0.0:
                since_det = now_s - track.last_seen_s
                # Smooth 60Hz velocity dead-reckoning between camera frames
                if not track.observed or since_det > self.freshness_s:
                    track.observed = False
                    if self._single_hand_mode:
                        track.predict_gap(since_det)
                elif not track.steady and since_det > 0.0 and track.speed_px_s > 95.0:
                    # Keep moving until the next reading, however slow the camera is.
                    track.lead_display(since_det, self._curve_lead if track.turning else self._lead)
                    track.emit_tail_along_move(track.display_pos, dt)
                else:
                    track.emit_tail_along_move(track.display_pos or track.smooth_pos, 0.0)

                track.step_tail_animation(dt)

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
        self, split_x: float = config.SPLIT_X, *, lock_sides: bool = True
    ) -> tuple[FingerTrack | None, FingerTrack | None]:
        """Return (p1_track, p2_track), locking at most one track per side of split_x."""
        # A continuous track cannot acquire the opponent's blade by crossing the divider.
        for track in self._tracks.values():
            if track.duel_side is None or not lock_sides:
                track.duel_side = int(track.raw_pos[0] >= split_x)
        left_candidates = [t for t in self._tracks.values()
                           if t.duel_side == 0 and t.raw_pos[0] < split_x]
        right_candidates = [t for t in self._tracks.values()
                            if t.duel_side == 1 and t.raw_pos[0] >= split_x]

        p1: FingerTrack | None = None
        if self._p1_id is not None:
            cand = self._tracks.get(self._p1_id)
            if cand is not None and cand in left_candidates:
                p1 = cand
            else:
                self._p1_id = None
        if p1 is None and left_candidates:
            p1 = min(left_candidates, key=lambda t: (t.smooth_pos[1], t.track_id))
            self._p1_id = p1.track_id

        p2: FingerTrack | None = None
        if self._p2_id is not None:
            cand = self._tracks.get(self._p2_id)
            if cand is not None and cand in right_candidates:
                p2 = cand
            else:
                self._p2_id = None
        if p2 is None and right_candidates:
            p2 = min(right_candidates, key=lambda t: (t.smooth_pos[1], t.track_id))
            self._p2_id = p2.track_id

        return (p1, p2)

    def begin_duel(self) -> None:
        """Acquire both players afresh after menu selection or rematch."""
        self._tracks.clear()
        self._primary_id = self._p1_id = self._p2_id = None
        self._last_det_s = None

    def step_all_tails(self, dt: float) -> None:
        """Advance circle-tail particle ages on frames where update_detections already ran."""
        if dt <= 0.0:
            return
        for track in self._tracks.values():
            track.step_tail_animation(dt)

    def advance_all_slice_segments(self) -> None:
        for track in self._tracks.values():
            track.advance_slice_segment()

    def reset_all_slice_segments(self) -> None:
        for track in self._tracks.values():
            track.reset_slice_segment()
