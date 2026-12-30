"""Live practice playfield. Bombs are visual only in this sandbox."""
from __future__ import annotations

import math
import random

import pygame

from src import config
from src.core.collision import Point, resolve_swipe_hits
from src.core.entities import (
    Bomb, Fruit, JuiceParticle, SlashFlash, SlicedHalf, juice_burst, make_halves,
)
from src.core.spawner import WaveSpawner
from src.ui.art_baker import bake_sprites, split_fruit_surface
from src.ui.theme import IDENTITY_SCALER, UIScaler


class SlicingSandbox:
    def __init__(
        self,
        viewport: pygame.Rect,
        rng: random.Random | None = None,
        sprites: dict[str, pygame.Surface] | None = None,
    ):
        self.rng = rng or random.Random()
        self.spawner = WaveSpawner(viewport, self.rng)
        self.sprites = sprites if sprites is not None else bake_sprites()
        self.targets: list[Fruit | Bomb] = []
        self.halves: list[SlicedHalf] = []
        self.particles: list[JuiceParticle] = []
        self.flashes: list[SlashFlash] = []
        self._start_segment = True
        self.last_sliced_count: int = 0
        self.last_combo_count: int = 0
        self._combo_timer: float = 0.0
        self._combo_count: int = 0
        self._combo_announced: bool = False

    def update(self, dt: float, swipes: list[tuple[Point, Point, float]] | None) -> None:
        """None means a render tick between detections, [] a detection with no hands."""
        bottom = self.spawner.viewport.bottom
        for half in self.halves:
            half.update(dt)
        self.halves = [h for h in self.halves if not h.fallen(bottom + 100)]
        for drop in self.particles:
            drop.update(dt)
        self.particles = [p for p in self.particles if p.age < p.lifetime]
        for flash in self.flashes:
            flash.age += dt
        self.flashes = [f for f in self.flashes if f.age < f.lifetime]

        self.targets.extend(self.spawner.update(dt))
        for target in self.targets:
            # Sweep the fruit over the same interval as the fingertip, even
            # when several render ticks elapse between camera detections.
            target.update(dt, start_segment=self._start_segment)
        self._start_segment = swipes is not None

        self.last_sliced_count = 0
        self.last_combo_count = 0
        if self._combo_timer > 0.0:
            self._combo_timer = max(0.0, self._combo_timer - dt)
            if self._combo_timer == 0.0:
                self._combo_count = 0
                self._combo_announced = False

        for start, end, speed in swipes or ():
            for hit in resolve_swipe_hits(start, end, speed, self.targets):
                if isinstance(hit.target, Fruit):
                    self._slice(hit.target, hit.cut_angle_rad)
                    self.last_sliced_count += 1
        if self.last_sliced_count > 0:
            self._combo_count += self.last_sliced_count
            self._combo_timer = config.COMBO_WINDOW_S
            if self._combo_count >= config.COMBO_MIN_COUNT and not self._combo_announced:
                self._combo_announced = True
                self.last_combo_count = self._combo_count
        self.targets = [t for t in self.targets if not t.sliced and not t.fallen(bottom + 64)]

    def _slice(self, fruit: Fruit, angle: float) -> None:
        fruit.sliced = True
        pieces = split_fruit_surface(
            self.sprites[fruit.kind], angle, rotation_deg=fruit.angle_deg,
            pulp="#FFDC45" if fruit.kind == "mango" else "#FFF3C4",
        )
        self.halves.extend(make_halves(fruit, angle, pieces))
        self.particles.extend(juice_burst(fruit, angle, self.rng))
        del self.particles[:-config.MAX_PARTICLES_PER_ARENA]
        self.flashes.append(SlashFlash(fruit.pos, angle))

    def draw(
        self,
        screen: pygame.Surface,
        effects: pygame.Surface,
        now_s: float,
        scaler: UIScaler = IDENTITY_SCALER,
    ) -> None:
        """Draw bodies to the playfield and translucent effects to the blade layer."""
        for target in self.targets:
            center_px = scaler.pt(target.pos)
            if isinstance(target, Bomb):
                sprite = self.sprites["bomb"]
                _draw_fuse(effects, target, now_s, scaler)
            else:
                sprite = pygame.transform.rotate(self.sprites[target.kind], target.angle_deg)
            screen.blit(sprite, sprite.get_rect(center=center_px))
        for half in self.halves:
            sprite = pygame.transform.rotate(half.sprite, half.angle_deg)
            screen.blit(sprite, sprite.get_rect(center=scaler.pt(half.pos)))

        for drop in self.particles:
            fade = 1 - drop.age / drop.lifetime
            radius = scaler.px(drop.radius * math.sqrt(fade), minimum=1)
            px, py = scaler.pt(drop.pos)
            pygame.draw.circle(effects, (*drop.color[:3], round(255 * fade)), (px, py), radius)
            if radius > scaler.px(3, minimum=2):
                pygame.draw.circle(
                    effects,
                    (255, 245, 212, round(220 * fade)),
                    (px - scaler.px(1), py - scaler.px(2)),
                    scaler.px(1),
                )

        for flash in self.flashes:
            fade = 1 - flash.age / flash.lifetime
            center = pygame.Vector2(scaler.pt(flash.pos))
            tangent = pygame.Vector2(scaler.px(45), 0).rotate_rad(flash.angle_rad)
            normal = pygame.Vector2(-tangent.y, tangent.x) * (0.09 * fade)
            pygame.draw.polygon(
                effects,
                (255, 255, 240, round(255 * fade)),
                [center - tangent, center + normal, center + tangent, center - normal],
            )


def _draw_fuse(layer: pygame.Surface, bomb: Bomb, now_s: float, scaler: UIScaler) -> None:
    pulse = round(115 + 45 * math.sin(9 * now_s))
    center_px = scaler.pt(bomb.pos)
    pygame.draw.circle(
        layer,
        (239, 68, 68, pulse),
        center_px,
        scaler.px(bomb.radius + 5),
        scaler.px(3, minimum=2),
    )
    tip = pygame.Vector2(center_px) + (scaler.px(25), -scaler.px(49))
    for i in range(7):
        age = (now_s * 5 + i / 7) % 1
        ray = pygame.Vector2(scaler.px(4 + age * 13), 0).rotate(i * 51 + now_s * 90)
        color = "#FDE047" if age < 0.55 else "#EF4444"
        pygame.draw.line(layer, color, tip + ray * 0.65, tip + ray, scaler.px(2, minimum=1))
    pygame.draw.circle(layer, "#FFFFC0", tip, scaler.px(3, minimum=2))
