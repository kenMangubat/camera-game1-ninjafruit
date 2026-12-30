"""Color tokens, font cache, glass panels, text outlines. See UI_DESIGN.md 2-3. (Task 5)"""
from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING

import pygame

from src import config

if TYPE_CHECKING:
    from src.vision.finger_tracks import FingerTrack


class Colors:
    """Named RGB/RGBA color tokens from UI_DESIGN.md §2."""

    BG_TWILIGHT_WASH = config.BG_TWILIGHT_WASH
    BG_FALLBACK_DARK = config.BG_FALLBACK_DARK
    PANEL_GLASS = config.PANEL_GLASS
    PANEL_GLASS_HOVER = config.PANEL_GLASS_HOVER
    PANEL_BORDER = config.PANEL_BORDER
    TEXT_PRIMARY = config.TEXT_PRIMARY
    TEXT_SECONDARY = config.TEXT_SECONDARY
    TEXT_MUTED = (100, 116, 139)
    TEXT_OUTLINE = config.TEXT_OUTLINE

    BLADE_P1_CORE = config.BLADE_P1_CORE
    BLADE_P1_GLOW = config.BLADE_P1_GLOW
    BLADE_P2_CORE = config.BLADE_P2_CORE
    BLADE_P2_GLOW = config.BLADE_P2_GLOW

    ACCENT_PLAY = config.ACCENT_PLAY
    ACCENT_1V1 = config.ACCENT_1V1
    ACCENT_DANGER = config.ACCENT_DANGER
    ACCENT_GOLD = config.ACCENT_GOLD


class FontBook:
    """Cached typography loader honoring optional assets/fonts/*.ttf overrides."""

    _FAMILIES: dict[str, tuple[str, list[str]]] = {
        "display": ("display.ttf", ["Bahnschrift", "Segoe UI Black", "Trebuchet MS", "Arial"]),
        "body": ("body.ttf", ["Segoe UI Semibold", "Segoe UI", "Calibri", "Arial"]),
        "mono": ("mono.ttf", ["Cascadia Mono", "Consolas", "Courier New"]),
    }

    def __init__(self, fonts_dir: Path = config.FONTS_DIR) -> None:
        self._fonts_dir = Path(fonts_dir)
        self._cache: dict[tuple[str, int, bool], pygame.font.Font] = {}

        # Pre-warm primary tokens from UI_DESIGN.md §3
        self.hero_title = self.get("display", 72, bold=True)
        self.screen_header = self.get("display", 52, bold=True)
        self.hud_score = self.get("display", 44, bold=True)
        self.hud_clock = self.get("mono", 36, bold=True)
        self.btn_primary = self.get("display", 28, bold=True)
        self.quiz_prompt_sp = self.get("body", 26, bold=True)
        self.quiz_prompt_1v1 = self.get("body", 20, bold=True)
        self.quiz_choice_sp = self.get("body", 22, bold=True)
        self.quiz_choice_1v1 = self.get("body", 18, bold=True)
        self.badge_label = self.get("display", 16, bold=True)
        self.caption = self.get("body", 15, bold=False)
        self.mono_small = self.get("mono", 15, bold=True)

    def get(self, family: str, size: int, bold: bool = True) -> pygame.font.Font:
        key = (family, size, bold)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        ttf_name, fallback_stack = self._FAMILIES.get(family, self._FAMILIES["body"])
        ttf_path = self._fonts_dir / ttf_name
        if ttf_path.exists():
            font = pygame.font.Font(str(ttf_path), size)
            font.set_bold(bold)
        else:
            font = pygame.font.SysFont(fallback_stack, size, bold=bold)
        self._cache[key] = font
        return font


def ease_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - x) ** 3


def ease_out_back(t: float, overshoot: float = 1.70158) -> float:
    x = max(0.0, min(1.0, t))
    c3 = overshoot + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + overshoot * ((x - 1.0) ** 2)


def build_twilight_vignette(width: int, height: int) -> pygame.Surface:
    """Create the cached twilight AR wash + soft 48 px edge vignette."""
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    surf.fill(Colors.BG_TWILIGHT_WASH)
    border = 48
    for i in range(border):
        alpha = int(55 * (1.0 - i / border))
        pygame.draw.rect(
            surf,
            (5, 8, 18, alpha),
            pygame.Rect(i, i, width - 2 * i, height - 2 * i),
            1,
        )
    return surf


def draw_glass_panel(
    surface: pygame.Surface,
    rect: pygame.Rect,
    fill: tuple[int, ...] = Colors.PANEL_GLASS,
    border: tuple[int, ...] = Colors.PANEL_BORDER,
    border_width: int = 2,
    border_radius: int = 16,
    shadow: bool = True,
) -> None:
    """Draw a translucent rounded glass card with optional subtle drop shadow."""
    if rect.width <= 0 or rect.height <= 0:
        return
    if shadow:
        shadow_surf = pygame.Surface((rect.width + 12, rect.height + 12), pygame.SRCALPHA)
        pygame.draw.rect(
            shadow_surf,
            (4, 7, 15, 110),
            pygame.Rect(0, 0, rect.width + 4, rect.height + 4),
            border_radius=border_radius + 2,
        )
        surface.blit(shadow_surf, (rect.x - 2, rect.y + 5))

    panel = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(panel, fill, panel.get_rect(), border_radius=border_radius)
    if border_width > 0:
        pygame.draw.rect(
            panel, border, panel.get_rect(), width=border_width, border_radius=border_radius
        )
    surface.blit(panel, rect.topleft)


def draw_text_outlined(
    surface: pygame.Surface,
    font: pygame.font.Font,
    text: str,
    color: tuple[int, int, int],
    pos: tuple[int, int],
    anchor: str = "topleft",
    outline_color: tuple[int, int, int] = Colors.TEXT_OUTLINE,
    outline_px: int = 2,
) -> pygame.Rect:
    """Render crisp text with a dark outline/shadow for readability over AR video."""
    main_surf = font.render(text, True, color)
    rect = main_surf.get_rect(**{anchor: pos})
    if outline_px > 0:
        out_surf = font.render(text, True, outline_color)
        for ox, oy in (
            (-outline_px, 0),
            (outline_px, 0),
            (0, -outline_px),
            (0, outline_px),
            (0, outline_px + 1),
        ):
            surface.blit(out_surf, (rect.x + ox, rect.y + oy))
    surface.blit(main_surf, rect)
    return rect


def wrap_text(
    font: pygame.font.Font, text: str, max_width: int, max_lines: int = 3
) -> list[str]:
    """Word-wrap text cleanly to fit within max_width pixels."""
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if font.size(candidate)[0] <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines - 1:
                break
    # Append any remaining words onto the final allowed line
    consumed = sum(len(line.split()) for line in lines) + len(current.split())
    if consumed < len(words):
        current = " ".join([current, *words[consumed:]])
    lines.append(current)
    return lines[:max_lines]


def draw_blade_trail(
    trail_surf: pygame.Surface,
    track: FingerTrack,
    glow_color: tuple[int, int, int],
    core_color: tuple[int, int, int],
) -> None:
    """Render the tapered 16 px -> 2 px blade ribbon and fingertip halo onto an alpha surface."""
    pts = list(track.trail)
    n = len(pts)
    if n >= 2:
        for i in range(n - 1):
            frac = (i + 1) / (n - 1)
            p1 = (int(pts[i][0]), int(pts[i][1]))
            p2 = (int(pts[i + 1][0]), int(pts[i + 1][1]))
            outer_w = max(2, int(round(2 + 14 * frac)))
            inner_w = max(1, int(round(1 + 5 * frac)))
            glow_alpha = int(40 + 140 * frac)
            core_alpha = int(80 + 175 * frac)

            pygame.draw.line(trail_surf, (*glow_color, glow_alpha), p1, p2, outer_w)
            pygame.draw.circle(trail_surf, (*glow_color, glow_alpha), p2, outer_w // 2)
            pygame.draw.line(trail_surf, (*core_color, core_alpha), p1, p2, inner_w)
            pygame.draw.circle(trail_surf, (*core_color, core_alpha), p2, inner_w // 2)

    cx, cy = int(round(track.smooth_pos[0])), int(round(track.smooth_pos[1]))
    pygame.draw.circle(trail_surf, (*glow_color, 95), (cx, cy), 14)


def draw_fingertip_reticle(
    screen: pygame.Surface,
    pos: tuple[float, float],
    glow_color: tuple[int, int, int],
    core_color: tuple[int, int, int],
    dwell_progress: float = 0.0,
    dwell_accent: tuple[int, int, int] | None = None,
) -> None:
    """Render the topmost fingertip reticle plus clockwise 360-deg dwell arc when hovering a button."""
    cx, cy = int(round(pos[0])), int(round(pos[1]))
    # 22 px radius thin outer ring (2 px stroke)
    pygame.draw.circle(screen, glow_color, (cx, cy), 22, 2)
    # 7 px solid glowing center dot
    pygame.draw.circle(screen, core_color, (cx, cy), 7)

    progress = max(0.0, min(1.0, dwell_progress))
    if progress > 0.005:
        arc_color = dwell_accent or glow_color
        radius = 26
        steps = max(4, int(round(48 * progress)))
        arc_pts: list[tuple[float, float]] = []
        for i in range(steps + 1):
            # Clockwise from 12 o'clock (-pi/2) -> full 360 deg
            angle = -math.pi * 0.5 + (2.0 * math.pi * progress) * (i / steps)
            arc_pts.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
        pygame.draw.lines(screen, arc_color, False, arc_pts, 4)
        pygame.draw.circle(screen, arc_color, (int(round(arc_pts[0][0])), int(round(arc_pts[0][1]))), 2)
        pygame.draw.circle(screen, Colors.TEXT_PRIMARY, (int(round(arc_pts[-1][0])), int(round(arc_pts[-1][1]))), 3)
