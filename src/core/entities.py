"""Ballistic bodies and short-lived effects for the slicing playfield."""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import random

import pygame

from src import config
from src.core.collision import Point


FRUIT_RADII = {"melon": 46, "tangelo": 38, "mango": 40, "kiwi": 34, "berry": 32}
BOMB_RADIUS = 40
JUICE_COLORS = {
    "melon": "#FB7185",
    "tangelo": "#FB923C",
    "mango": "#FACC15",
    "kiwi": "#A3E635",
    "berry": "#F43F5E",
}


@dataclass(slots=True)
class Body:
    pos: Point
    velocity: Point
    angle_deg: float = 0.0  # pygame rotation, positive counterclockwise
    spin_deg_s: float = 0.0
    gravity: float = config.BASE_GRAVITY
    prev_pos: Point = field(init=False)

    def __post_init__(self) -> None:
        self.prev_pos = self.pos

    def update(self, dt: float, *, start_segment: bool = True) -> None:
        if start_segment:
            self.prev_pos = self.pos
        x, y = self.pos
        vx, vy = self.velocity
        self.pos = (x + vx * dt, y + (vy + 0.5 * self.gravity * dt) * dt)
        self.velocity = (vx, vy + self.gravity * dt)
        self.angle_deg = (self.angle_deg + self.spin_deg_s * dt) % 360

    def fallen(self, bottom: float) -> bool:
        return self.velocity[1] > 0 and self.pos[1] > bottom


@dataclass(slots=True, kw_only=True)
class Fruit(Body):
    kind: str
    sliced: bool = False
    radius: float = field(init=False)

    def __post_init__(self) -> None:
        Body.__post_init__(self)
        self.radius = FRUIT_RADII[self.kind]


@dataclass(slots=True)
class Bomb(Body):
    radius: float = BOMB_RADIUS
    sliced: bool = False


@dataclass(slots=True, kw_only=True)
class SlicedHalf(Body):
    sprite: pygame.Surface


@dataclass(slots=True)
class JuiceParticle:
    pos: Point
    velocity: Point
    color: pygame.Color
    radius: float
    lifetime: float
    age: float = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        x, y = self.pos
        vx, vy = self.velocity
        self.pos = (x + vx * dt, y + (vy + 425 * dt) * dt)
        self.velocity = (vx, vy + 850 * dt)


@dataclass(slots=True)
class SlashFlash:
    pos: Point
    angle_rad: float
    age: float = 0.0
    lifetime: float = 0.14


@dataclass(slots=True)
class FloatingPopup:
    """Floating '+10' or '3x COMBO! +10' score callout spawned at the cut location."""

    pos: Point
    text: str
    color: tuple[int, int, int]
    is_combo: bool = False
    age: float = 0.0
    lifetime: float = 0.80


@dataclass(slots=True)
class MissedMarker:
    """Bottom-edge warning callout ('-1 LIFE') when an unsliced fruit falls off screen."""

    pos: Point
    age: float = 0.0
    lifetime: float = 0.90


def make_halves(
    fruit: Fruit, cut_angle_rad: float, sprites: tuple[pygame.Surface, pygame.Surface]
) -> list[SlicedHalf]:
    """Place horizontal cut pieces back along the screen-space cut normal."""
    nx, ny = -math.sin(cut_angle_rad), math.cos(cut_angle_rad)
    x, y = fruit.pos
    vx, vy = fruit.velocity
    halves = []
    for sign, sprite in zip((-1, 1), sprites):
        offset = sign * sprite.get_height() / 2
        halves.append(SlicedHalf(
            pos=(x + nx * offset, y + ny * offset),
            velocity=(vx + sign * nx * 115, vy + sign * ny * 115),
            angle_deg=-math.degrees(cut_angle_rad),
            spin_deg_s=sign * 260,
            gravity=fruit.gravity,
            sprite=sprite,
        ))
    return halves


def juice_burst(fruit: Fruit, angle: float, rng: random.Random) -> list[JuiceParticle]:
    color = pygame.Color(JUICE_COLORS[fruit.kind])
    drops = []
    for _ in range(rng.randint(14, 20)):
        direction = angle + rng.uniform(-1.3, 1.3) + rng.choice((0, math.pi))
        speed = rng.uniform(110, 440)
        drops.append(JuiceParticle(
            fruit.pos,
            (speed * math.cos(direction), speed * math.sin(direction) - 110),
            color.lerp("white", rng.uniform(0, 0.35)),
            rng.uniform(3, 8),
            rng.uniform(0.18, 0.55),
        ))
    return drops
