"""Progressive ballistic fruit & bomb wave spawner with gentle early pacing."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

import pygame

from src import config
from src.core.entities import Bomb, Fruit, FRUIT_RADII


class WaveSpawner:
    """Launches scattered fruits with progressive 5-tier pacing so early play is never overwhelming."""

    # Keep each launch slot farther apart than the longest duel flight (~2.3s).
    DUEL_INTERVAL_S = (2.40, 2.70)
    DUEL_STAGGER_S = 0.50

    def __init__(
        self,
        viewport: pygame.Rect,
        rng: random.Random | None = None,
        *,
        enable_bombs: bool = False,
        duel: bool = False,
    ) -> None:
        self.viewport = viewport
        self.rng = rng or random.Random()
        self.enable_bombs = enable_bombs
        self.duel = duel
        self.elapsed_s: float = 0.0
        self.until_wave: float = 0.0
        self._pending: list[tuple[float, Fruit | Bomb]] = []

    @property
    def tier(self) -> int:
        if self.elapsed_s < 20.0:
            return 1
        if self.elapsed_s < 45.0:
            return 2
        if self.elapsed_s < 75.0:
            return 3
        if self.elapsed_s < 110.0:
            return 4
        return 5

    def _tier_params(self) -> tuple[tuple[int, ...], tuple[float, float], float, float, int]:
        """Return (fruit_count_choices, interval_range_s, gravity_scale, bomb_prob, max_active)."""
        if self.duel:
            return ((1, 2), self.DUEL_INTERVAL_S, 1.02, 0.20, 2)
        t = self.tier
        if t == 1:
            return ((1, 1, 1, 2), (2.15, 2.65), 0.90, 0.12, 3)
        if t == 2:
            return ((1, 2, 2), (1.85, 2.30), 0.96, 0.18, 4)
        if t == 3:
            return ((2, 2, 3), (1.60, 2.00), 1.02, 0.24, 5)
        if t == 4:
            return ((2, 3, 3, 4), (1.45, 1.80), 1.08, 0.28, 6)
        return ((3, 3, 4), (1.30, 1.65), 1.15, 0.34, 7)

    def update(self, dt: float, active_target_count: int = 0) -> list[Fruit | Bomb]:
        """Advance difficulty clock, release staggered items, and schedule next wave."""
        self.elapsed_s += dt
        released: list[Fruit | Bomb] = []

        if self._pending:
            still_waiting: list[tuple[float, Fruit | Bomb]] = []
            for delay, entity in self._pending:
                delay -= dt
                if delay <= 0.0:
                    released.append(entity)
                else:
                    still_waiting.append((delay, entity))
            self._pending = still_waiting

        _, interval_range, _, _, max_active = self._tier_params()
        self.until_wave -= dt
        if self.until_wave <= 0.0:
            # Avoid crowding the playfield if several fruits are still airborne
            if active_target_count + len(self._pending) >= max_active:
                self.until_wave = 0.25
                return released

            self.until_wave = self.rng.uniform(*interval_range)
            wave = self.launch_wave()
            delay_cursor = 0.0
            for idx, entity in enumerate(wave):
                if idx == 0:
                    released.append(entity)
                else:
                    delay_cursor += self.rng.uniform(0.18, 0.38)
                    self._pending.append((delay_cursor, entity))

        return released

    def launch_wave(self, count_override: int | None = None) -> list[Fruit | Bomb]:
        """Generate a wave of scattered fruits (and optional bomb) with independent arcs."""
        rng = self.rng
        count_choices, _, grav_scale, bomb_prob, _ = self._tier_params()
        fruit_count = count_override if count_override is not None else rng.choice(count_choices)
        all_kinds = list(FRUIT_RADII)
        kinds = [rng.choice(all_kinds) for _ in range(fruit_count)]
        if fruit_count <= len(all_kinds):
            kinds = rng.sample(all_kinds, fruit_count)

        if self.enable_bombs and rng.random() < bomb_prob:
            if self.duel:
                kinds = [kinds[0], "bomb"]
            else:
                kinds.insert(rng.randint(0, len(kinds)), "bomb")

        margin = self.viewport.width * 0.15 if self.duel else 70
        left = self.viewport.left + margin
        right = self.viewport.right - margin
        span = max(1.0, float(right - left))
        y = float(self.viewport.bottom + 50)
        gravity = config.BASE_GRAVITY * grav_scale

        # Independent horizontal launch points across the full width
        launch_xs: list[float] = []
        min_sep = min(95.0, span / (len(kinds) + 1))
        for _ in kinds:
            chosen_x = rng.uniform(left, right)
            for _attempt in range(8):
                cand = rng.uniform(left, right)
                if all(abs(cand - prev) >= min_sep for prev in launch_xs):
                    chosen_x = cand
                    break
            launch_xs.append(chosen_x)
        rng.shuffle(launch_xs)

        # Distinct apex heights within [115..292] so fruits never align in a flat row
        band_low = self.viewport.top + 115.0
        band_high = self.viewport.top + 292.0
        slice_h = (band_high - band_low) / max(1, len(kinds))
        apex_ys = [
            rng.uniform(band_low + i * slice_h, band_low + (i + 1) * slice_h)
            for i in range(len(kinds))
        ]
        rng.shuffle(apex_ys)

        wave: list[Fruit | Bomb] = []
        for kind, start_x, apex_y in zip(kinds, launch_xs, apex_ys):
            mid_x = (left + right) * 0.5
            if start_x < mid_x:
                end_x = rng.uniform(max(left, start_x - 160.0), right)
            else:
                end_x = rng.uniform(left, min(right, start_x + 160.0))

            height = y - apex_y
            vy = -math.sqrt(2.0 * gravity * height)
            flight_time = -2.0 * vy / gravity
            vx = (end_x - start_x) / flight_time
            pos = (start_x, y)

            if kind == "bomb":
                wave.append(Bomb(pos, (vx, vy), gravity=gravity))
            else:
                wave.append(
                    Fruit(
                        pos,
                        (vx, vy),
                        angle_deg=rng.uniform(-45.0, 45.0),
                        spin_deg_s=rng.uniform(-220.0, 220.0),
                        gravity=gravity,
                        kind=kind,
                    )
                )
        return wave


@dataclass(frozen=True)
class MatchWaveSeed:
    """One lane-local launch schedule. Neither player's actions consume its RNG."""

    events: tuple[tuple[float, Fruit | Bomb], ...]

    @classmethod
    def generate(cls, seed: int) -> MatchWaveSeed:
        rng = random.Random(seed)
        source = WaveSpawner(pygame.Rect(0, 0, config.SPLIT_X, config.SCREEN_HEIGHT),
                             rng, enable_bombs=True, duel=True)
        events = []
        now = 0.0
        fastest, slowest = source.DUEL_INTERVAL_S
        wave_index = 0
        while now < config.MATCH_1V1_DURATION_S:
            # Give each player a single fruit to aim at on the first two waves.
            source.enable_bombs = wave_index >= 2
            wave = source.launch_wave(count_override=1 if wave_index < 2 else None)
            wave_index += 1
            for i, body in enumerate(wave):
                launch = now + i * source.DUEL_STAGGER_S
                if launch < config.MATCH_1V1_DURATION_S:
                    events.append((launch, body))
            now += slowest - (slowest - fastest) * now / config.MATCH_1V1_DURATION_S
        return cls(tuple(events))


class MatchSpawner(WaveSpawner):
    """Advance through the shared schedule only while this lane is active."""

    def __init__(self, viewport: pygame.Rect, schedule: MatchWaveSeed):
        super().__init__(viewport, enable_bombs=True, duel=True)
        self.schedule = schedule
        self.index = 0

    def update(self, dt: float, active_target_count: int = 0) -> list[Fruit | Bomb]:
        self.elapsed_s += dt
        released = []
        while self.index < len(self.schedule.events):
            when, body = self.schedule.events[self.index]
            if when > self.elapsed_s:
                break
            x, y = body.pos
            released.append(replace(body, pos=(self.viewport.left + x, self.viewport.top + y)))
            self.index += 1
        return released
