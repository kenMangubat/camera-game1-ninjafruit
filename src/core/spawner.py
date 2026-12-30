"""Ballistic cluster launches for the live slicing sandbox."""
import math
import random

import pygame

from src import config
from src.core.entities import Bomb, Fruit, FRUIT_RADII


class WaveSpawner:
    def __init__(self, viewport: pygame.Rect, rng: random.Random | None = None) -> None:
        self.viewport = viewport
        self.rng = rng or random.Random()
        self.until_wave = 0.0

    def update(self, dt: float) -> list[Fruit | Bomb]:
        self.until_wave -= dt
        if self.until_wave > 0:
            return []
        self.until_wave += 1.45
        return self.launch_wave()

    def launch_wave(self) -> list[Fruit | Bomb]:
        rng = self.rng
        kinds = rng.sample(list(FRUIT_RADII), rng.randint(3, 4))
        if rng.random() < 0.2:
            kinds.insert(rng.choice((0, len(kinds))), "bomb")

        # Keep the cluster within reach of one swipe around its apex.
        left, right = self.viewport.left + 70, self.viewport.right - 70
        gap = min(114, (right - left) / (len(kinds) - 1))
        span = gap * (len(kinds) - 1)
        start = rng.uniform(left, right - span)
        end = rng.uniform(max(left, start - 360), min(right - span, start + 360))
        y = self.viewport.bottom + 50
        apex = self.viewport.top + rng.uniform(135, 275)
        wave = []
        for i, kind in enumerate(kinds):
            height = y - (apex + rng.uniform(-25, 25))
            vy = -math.sqrt(2 * config.BASE_GRAVITY * height)
            flight_time = -2 * vy / config.BASE_GRAVITY
            vx = (end - start) / flight_time
            pos = (start + i * gap, y)
            if kind == "bomb":
                wave.append(Bomb(pos, (vx, vy)))
            else:
                wave.append(Fruit(
                    pos, (vx, vy), angle_deg=rng.uniform(-25, 25),
                    spin_deg_s=rng.uniform(-220, 220), kind=kind,
                ))
        return wave
