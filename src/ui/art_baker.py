"""Original 2x procedural artwork and swipe-aligned sprite cuts."""
from __future__ import annotations

import math
from pathlib import Path

import pygame

from src import config
from src.core.entities import BOMB_RADIUS, FRUIT_RADII
from src.core.collision import Point


def _polar(radius: float, degrees: float) -> Point:
    a = math.radians(degrees)
    return radius * math.cos(a), radius * math.sin(a)


class _Canvas:
    """Draw in logical pixels about the hit circle's center."""

    def __init__(self, extent: int):
        self.center = 2 * extent
        self.surface = pygame.Surface((4 * extent, 4 * extent), pygame.SRCALPHA)

    def point(self, xy):
        return (self.center + round(2 * xy[0]), self.center + round(2 * xy[1]))

    def dot(self, color, radius, xy=(0, 0)):
        pygame.draw.circle(self.surface, color, self.point(xy), round(2 * radius))

    def poly(self, color, points):
        pygame.draw.polygon(self.surface, color, [self.point(p) for p in points])

    def stroke(self, color, width, points):
        points = list(points)
        pygame.draw.lines(self.surface, color, False, [self.point(p) for p in points], round(2 * width))
        for p in points:
            self.dot(color, width / 2, p)

    def arc(self, color, width, radius, start, end):
        self.stroke(color, width, (_polar(radius, a) for a in range(start, end + 1, 2)))

    def dome(self, radius, shadow, light):
        for i in range(32):
            t = i / 32
            self.dot(pygame.Color(shadow).lerp(light, t), radius * (1 - t),
                     (-0.38 * radius * t, -0.45 * radius * t))

    def gloss(self, radius):
        self.arc("#FFF8DF", 3, radius, 210, 240)
        self.arc("white", 1.5, radius - 2, 216, 230)
        self.dot("white", 1.8, _polar(radius, 250))


def _melon(c: _Canvas):
    c.dot("#043D37", 46)
    c.dot("#065F46", 44.5)
    for a in range(0, 360, 24):
        c.poly("#10B981", [_polar(38, a - 7), _polar(45, a), _polar(45, a + 9),
                           _polar(40, a + 5), _polar(36, a + 12)])
    c.dot("#A7F3D0", 39)
    c.dot("#D1FAE5", 37)
    c.dome(34, "#E51B4D", "#FF837C")
    c.arc("#FFB08D", 1, 32, 6, 108)
    for a in range(0, 360, 45):
        p = _polar(23, a)
        c.dot("#431535", 2.3, p)
        c.poly("#28132D", [p, _polar(23, a - 6), _polar(17, a), _polar(23, a + 6)])
        c.dot("#FFC4AC", 0.7, _polar(22, a + 2))
        c.dot("#F43F5E", 1.5, _polar(12, a + 19))
    c.gloss(30)


def _tangelo(c: _Canvas):
    c.dome(38, "#DD420C", "#FFBE32")
    c.arc("#F97316", 2, 36, 160, 336)
    for a in range(0, 360, 12):
        c.dot("#FFB043", 0.8, _polar(36, a))
    c.dot("#FEF3C7", 33)
    for a in range(0, 360, 45):
        for radius, color in [(31, "#EA580C"), (28, "#FF8121")]:
            c.poly(color, [_polar(3, a + 22)] +
                   [_polar(radius, a + i) for i in range(2, 44, 2)])
        for i in (10, 22, 34):
            c.stroke("#FFAA42", 2, [_polar(9, a + i), _polar(25, a + i)])
            c.dot("#FFD584", 1.2, _polar(23 if i == 22 else 17, a + i))
        c.arc("#FFCA73", 1, 29, a + 6, a + 32)
    c.dot("#FFF7CE", 4)
    c.gloss(34)


def _kiwi(c: _Canvas):
    c.dot("#6E371B", 34)
    c.dot("#92400E", 33)
    c.dot("#D88F3D", 31)
    c.dome(30, "#65AC0B", "#DDFF64")
    for a in range(0, 360, 10):
        c.stroke("#84CC16", 1.4, [_polar(11, a), _polar(25 + a % 3, a)])
    for a in range(0, 360, 30):
        c.stroke("#202D1B", 2.8, [_polar(17, a), _polar(19, a)])
        c.dot("#FFF9D1", 0.6, _polar(17, a))
    c.poly("#ECFCCB", [_polar(15 if i % 2 else 9, i * 30) for i in range(12)])
    c.dot("#FFFFDC", 6)
    c.gloss(27)


def _mango(c: _Canvas):
    # Offset the two lobes of the oval, then build a warm blush on one cheek.
    for i in range(46):
        t = i / 46
        if t < 0.48:
            color = pygame.Color("#FB7185").lerp("#FBBF24", t / 0.48)
        else:
            color = pygame.Color("#FBBF24").lerp("#FFF28A", (t - 0.48) / 0.52)
        outline = []
        for a in range(0, 360, 4):
            u, v = _polar(1, a)
            x = 34 * u * (1 + 0.15 * v) + 11 * v
            outline.append((x * (1 - t) - 11 * t, 40 * v * (1 - t) - 12 * t))
        c.poly(color, outline)
    c.stroke("#73401C", 4, [(-11, -34), (-15, -43)])
    c.poly("#047857", [(-12, -37), (-3, -46), (11, -47), (25, -40), (14, -32), (1, -31)])
    c.poly("#22C55E", [(-12, -37), (-3, -46), (11, -47), (25, -40), (6, -40)])
    c.stroke("#B4EF64", 1.5, [(-11, -37), (3, -41), (16, -41)])
    c.stroke("#FFF9D9", 4, [(-26, -7), (-26, -14), (-23, -21), (-19, -25)])
    c.dot("white", 2, (-25, 0))
    for p in [(28, 8), (24, 16), (31, 13), (27, 19), (22, 23)]:
        c.dot("#FFBC63", 1.4, p)


def _berry(c: _Canvas):
    for i in range(36):
        t = i / 36
        color = (pygame.Color("#AE093B").lerp("#E11D48", i / 6) if i < 6
                 else pygame.Color("#E11D48").lerp("#FF5473", (i - 6) / 30))
        points = []
        for a in range(0, 360, 3):
            u, v = _polar(1, a)
            x = 31 * u * (1 - 0.32 * v)
            y = 30 * v + 12 * max(0, -v) ** 18
            points.append((x * (1 - t) - 9 * t, y * (1 - t) - 10 * t))
        c.poly(color, points)
    for y, count in [(-10, 4), (0, 5), (10, 4), (19, 3)]:
        for i in range(count):
            x = (i - (count - 1) / 2) * 10
            c.dot("#AF1041", 2, (x, y + 1))
            c.poly("#FDE047", [(x - 1.6, y - 1.5), (x + 1.6, y - 1.5), (x, y + 2.5)])
    c.stroke("#146343", 4, [(0, -19), (5, -33)])
    for a in (195, 345, 145, 35, 90):
        def leaf(r, offset):
            x, y = _polar(r, a + offset)
            return x, y - 23
        length = 17 if a != 90 else 11
        c.poly("#16A34A", [(0, -23), leaf(10, -38), leaf(length, 0), leaf(10, 38)])
        c.poly("#86DC49", [(0, -23), leaf(10, -38), leaf(length, 0)])
    c.dot("white", 3.2, (-24, -10))
    c.dot("#FFD0CE", 1.5, (-26, -4))


def _bomb(c: _Canvas):
    fuse = [(0, -44), (3, -52), (10, -56), (19, -55), (25, -49)]
    c.stroke("#7C4127", 5, fuse)
    c.stroke("#FCD58A", 2.5, fuse)
    for p in fuse:
        c.dot("#B45309", 1.5, p)
    c.poly("#D97706", [(-11, -34), (-10, -46), (10, -46), (11, -34)])
    c.stroke("#FBBF24", 3, [(-10, -45), (10, -45)])
    c.dot("#0F172A", 40)
    c.dome(37, "#10192C", "#475569")
    c.dot("#1E293B", 28)
    c.arc("#94A3B8", 2.5, 34, 204, 256)
    c.arc("#EF4444", 2, 36, 23, 95)
    c.arc("#FBBF24", 8, 11, 200, 420)
    c.stroke("#FBBF24", 8, [_polar(11, 60), (0, 10)])
    c.dot("#FBBF24", 4.5, (0, 20))


_PAINTERS = {"melon": _melon, "tangelo": _tangelo, "mango": _mango,
             "kiwi": _kiwi, "berry": _berry, "bomb": _bomb}


def bake_sprites(
    images_dir: Path = config.IMAGES_DIR,
    pixel_scale: float = 1.0,
) -> dict[str, pygame.Surface]:
    """Bake once after startup. PNGs retain aspect ratio and transparency."""
    sprites = {}
    for kind, radius in {**FRUIT_RADII, "bomb": BOMB_RADIUS}.items():
        extent = radius + (20 if kind == "bomb" else 8)
        c = _Canvas(extent)
        path = images_dir / f"{kind}.png"
        if path.is_file():
            image = pygame.image.load(path)
            size = image.get_rect().fit((0, 0, 4 * radius, 4 * radius)).size
            # Indexed PNGs must be expanded before smoothscale.
            rgba = pygame.Surface(image.get_size(), pygame.SRCALPHA)
            rgba.blit(image, (0, 0))
            image = pygame.transform.smoothscale(rgba, size)
            c.surface.blit(image, image.get_rect(center=c.surface.get_rect().center))
        else:
            _PAINTERS[kind](c)
        out_dim = max(4, int(round(2 * extent * pixel_scale)))
        if out_dim % 2 == 1:
            out_dim += 1
        sprites[kind] = pygame.transform.smoothscale(c.surface, (out_dim, out_dim))
    return sprites


def split_fruit_surface(
    sprite: pygame.Surface, cut_angle_rad: float, *, rotation_deg: float = 0,
    pulp: str = "#FFF3C4",
) -> tuple[pygame.Surface, pygame.Surface]:
    """Align the cut horizontally. The halves rotate back when rendered."""
    aligned = pygame.transform.rotate(sprite, rotation_deg + math.degrees(cut_angle_rad))
    w, h = aligned.get_size()
    mid = h // 2
    # Change RGB only. The fruit's original alpha clips the rim to its silhouette.
    aligned.fill((*pygame.Color(pulp)[:3], 255), (0, mid - 3, w, 6), pygame.BLEND_RGB_MAX)
    return (aligned.subsurface((0, 0, w, mid)),
            aligned.subsurface((0, mid, w, h - mid)))
