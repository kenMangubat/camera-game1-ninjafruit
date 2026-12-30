"""Ballistic scattered fruit & bomb launches with staggered timing."""
from __future__ import annotations

import math
import random

import pygame

from src import config
from src.core.entities import Bomb, Fruit, FRUIT_RADII


class WaveSpawner:
    """Launches fruits & bombs from varied launch points, heights, arcs, and staggered delays."""

    def __init__(self, viewport: pygame.Rect, rng: random.Random | None = None) -> None:
        self.viewport = viewport
        self.rng = rng or random.Random()
        self.until_wave: float = 0.0
        self._pending: list[tuple[float, Fruit | Bomb]] = []

    def update(self, dt: float) -> list[Fruit | Bomb]:
        """Release any staggered entities whose delay expired and schedule new waves."""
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

        self.until_wave -= dt
        if self.until_wave <= 0.0:
            self.until_wave += self.rng.uniform(1.30, 1.85)
            wave = self.launch_wave()
            # Stagger individual launches across 0.0s .. ~0.60s so fruits never rise as a flat row.
            delay_cursor = 0.0
            for idx, entity in enumerate(wave):
                if idx == 0:
                    released.append(entity)
                else:
                    # Mix occasional close pairs (for combos) with wider organic pauses
                    delay_cursor += self.rng.uniform(0.08, 0.28)
                    self._pending.append((delay_cursor, entity))

        return released

    def launch_wave(self) -> list[Fruit | Bomb]:
        """Generate a varied wave of 3-4 fruits (plus optional bomb) with independent arcs."""
        rng = self.rng
        kinds = rng.sample(list(FRUIT_RADII), rng.randint(3, 4))
        if rng.random() < 0.22:
            kinds.insert(rng.randint(0, len(kinds)), "bomb")

        left = self.viewport.left + 70
        right = self.viewport.right - 70
        span = max(1.0, float(right - left))
        y = float(self.viewport.bottom + 50)

        # Pick well-distributed random launch X positions anywhere across the viewport
        # without enforcing a rigid grid spacing.
        launch_xs: list[float] = []
        min_sep = min(85.0, span / (len(kinds) + 1))
        for _ in kinds:
            chosen_x = rng.uniform(left, right)
            for _attempt in range(8):
                cand = rng.uniform(left, right)
                if all(abs(cand - prev) >= min_sep for prev in launch_xs):
                    chosen_x = cand
                    break
            launch_xs.append(chosen_x)
        rng.shuffle(launch_xs)

        # Choose varied apex heights across the entire vertical band [110, 300]
        # so simultaneously airborne fruits sit at distinct elevations.
        band_low = self.viewport.top + 115.0
        band_high = self.viewport.top + 292.0
        slice_h = (band_high - band_low) / len(kinds)
        apex_ys = [
            rng.uniform(band_low + i * slice_h, band_low + (i + 1) * slice_h)
            for i in range(len(kinds))
        ]
        rng.shuffle(apex_ys)

        wave: list[Fruit | Bomb] = []
        for kind, start_x, apex_y in zip(kinds, launch_xs, apex_ys):
            # Allow wide criss-crossing arcs across the viewport while keeping landing inside [left, right]
            mid_x = (left + right) * 0.5
            if start_x < mid_x:
                # Left-side launch can arc gently or sweep far across to the right
                end_x = rng.uniform(max(left, start_x - 180.0), right)
            else:
                # Right-side launch can arc gently or sweep far across to the left
                end_x = rng.uniform(left, min(right, start_x + 180.0))

            height = y - apex_y
            vy = -math.sqrt(2.0 * config.BASE_GRAVITY * height)
            flight_time = -2.0 * vy / config.BASE_GRAVITY
            vx = (end_x - start_x) / flight_time
            pos = (start_x, y)

            if kind == "bomb":
                wave.append(Bomb(pos, (vx, vy)))
            else:
                wave.append(
                    Fruit(
                        pos,
                        (vx, vy),
                        angle_deg=rng.uniform(-45.0, 45.0),
                        spin_deg_s=rng.uniform(-220.0, 220.0),
                        kind=kind,
                    )
                )
        return wave
