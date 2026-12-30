"""Color tokens, native HiDPI UIScaler, direct TTF FontBook, and studio glass UI helpers."""
from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING

import numpy as np
import pygame

from src import config

if TYPE_CHECKING:
    from src.vision.finger_tracks import FingerTrack


def enable_windows_dpi_awareness() -> None:
    """Prevent Windows DWM 125%/150% bitmap stretching so Pygame renders 1:1 physical pixels."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:
        import ctypes

        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


@dataclass(frozen=True)
class UIScaler:
    """Maps 1280x720 logical coordinates directly to native physical display pixels."""

    phys_width: int = config.SCREEN_WIDTH
    phys_height: int = config.SCREEN_HEIGHT
    scale: float = 1.0
    offset_x: int = 0
    offset_y: int = 0
    view_width: int = config.SCREEN_WIDTH
    view_height: int = config.SCREEN_HEIGHT

    @classmethod
    def for_surface(
        cls,
        phys_width: int,
        phys_height: int,
        logical_width: int = config.SCREEN_WIDTH,
        logical_height: int = config.SCREEN_HEIGHT,
    ) -> UIScaler:
        scale = min(phys_width / logical_width, phys_height / logical_height)
        view_w = max(1, int(round(logical_width * scale)))
        view_h = max(1, int(round(logical_height * scale)))
        off_x = (phys_width - view_w) // 2
        off_y = (phys_height - view_h) // 2
        return cls(
            phys_width=phys_width,
            phys_height=phys_height,
            scale=scale,
            offset_x=off_x,
            offset_y=off_y,
            view_width=view_w,
            view_height=view_h,
        )

    def px(self, logical_val: float, minimum: int = 1) -> int:
        if logical_val <= 0:
            return 0
        return max(minimum, int(round(logical_val * self.scale)))

    def x(self, lx: float) -> int:
        return self.offset_x + int(round(lx * self.scale))

    def y(self, ly: float) -> int:
        return self.offset_y + int(round(ly * self.scale))

    def pt(self, xy: tuple[float, float]) -> tuple[int, int]:
        return (self.x(xy[0]), self.y(xy[1]))

    def rect(self, logical_rect: pygame.Rect) -> pygame.Rect:
        return pygame.Rect(
            self.x(logical_rect.x),
            self.y(logical_rect.y),
            max(1, int(round(logical_rect.width * self.scale))),
            max(1, int(round(logical_rect.height * self.scale))),
        )


IDENTITY_SCALER = UIScaler()


class Colors:
    """Named RGB/RGBA color tokens from UI_DESIGN.md §2."""

    BG_TWILIGHT_WASH = config.BG_TWILIGHT_WASH
    BG_FALLBACK_DARK = config.BG_FALLBACK_DARK
    PANEL_GLASS = config.PANEL_GLASS
    PANEL_GLASS_HOVER = config.PANEL_GLASS_HOVER
    PANEL_BORDER = config.PANEL_BORDER
    TEXT_PRIMARY = config.TEXT_PRIMARY
    TEXT_BRIGHT_SECONDARY = (203, 213, 225)  # High-clarity #CBD5E1 for subtitles & pills
    TEXT_SECONDARY = config.TEXT_SECONDARY
    TEXT_MUTED = (120, 136, 160)
    TEXT_OUTLINE = config.TEXT_OUTLINE
    HERO_ACCENT_CYAN = (56, 189, 248)  # Crisp #38BDF8 studio highlight

    BLADE_P1_CORE = config.BLADE_P1_CORE
    BLADE_P1_GLOW = config.BLADE_P1_GLOW
    BLADE_P2_CORE = config.BLADE_P2_CORE
    BLADE_P2_GLOW = config.BLADE_P2_GLOW

    ACCENT_PLAY = config.ACCENT_PLAY
    ACCENT_1V1 = config.ACCENT_1V1
    ACCENT_DANGER = config.ACCENT_DANGER
    ACCENT_GOLD = config.ACCENT_GOLD


class FontBook:
    """Loads true native Windows .ttf weights at physical HiDPI pixel sizes (zero fake-bold blur)."""

    _WIN_FONTS = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"

    # Ordered (custom_asset_name, native_windows_ttf_candidates, sysfont_fallbacks, allow_synth_bold)
    _SPECS: dict[str, tuple[str, tuple[str, ...], list[str], bool]] = {
        "heavy": (
            "heavy.ttf",
            ("seguibl.ttf", "segoeuib.ttf", "arialbd.ttf"),
            ["Segoe UI Black", "Segoe UI", "Arial"],
            False,
        ),
        "display": (
            "display.ttf",
            ("segoeuib.ttf", "arialbd.ttf", "calibrib.ttf"),
            ["Segoe UI", "Arial"],
            False,
        ),
        "semibold": (
            "semibold.ttf",
            ("seguisb.ttf", "segoeuib.ttf", "calibrib.ttf"),
            ["Segoe UI Semibold", "Segoe UI", "Calibri", "Arial"],
            False,
        ),
        "body": (
            "body.ttf",
            ("seguisb.ttf", "segoeui.ttf", "calibri.ttf"),
            ["Segoe UI Semibold", "Segoe UI", "Calibri", "Arial"],
            False,
        ),
        "mono": (
            "mono.ttf",
            ("consolab.ttf", "consola.ttf", "courbd.ttf"),
            ["Consolas", "Courier New"],
            False,
        ),
    }

    def __init__(self, fonts_dir: Path = config.FONTS_DIR, scale: float = 1.0) -> None:
        self._fonts_dir = Path(fonts_dir)
        self.scale = max(0.5, float(scale))
        self._cache: dict[tuple[str, int], pygame.font.Font] = {}

        # Pre-warm studio typography hierarchy at native physical pixel size
        self.hero_title = self.get("heavy", 72)
        self.screen_header = self.get("heavy", 50)
        self.hud_score = self.get("display", 44)
        self.hud_clock = self.get("mono", 34)
        self.btn_primary = self.get("display", 30)
        self.btn_compact = self.get("display", 16)
        self.card_subtitle = self.get("semibold", 15)
        self.pill_label = self.get("semibold", 14)
        self.eyebrow = self.get("display", 13)
        self.quiz_prompt_sp = self.get("semibold", 26)
        self.quiz_prompt_1v1 = self.get("semibold", 20)
        self.quiz_choice_sp = self.get("semibold", 22)
        self.quiz_choice_1v1 = self.get("semibold", 18)
        self.badge_label = self.get("semibold", 14)
        self.caption = self.get("semibold", 15)
        self.mono_small = self.get("mono", 14)
        self.mono_micro = self.get("semibold", 13)

    def _resolve_ttf(self, family: str) -> Path | None:
        custom_name, win_candidates, _, _ = self._SPECS.get(family, self._SPECS["body"])
        custom_path = self._fonts_dir / custom_name
        if custom_path.is_file():
            return custom_path
        for fname in win_candidates:
            candidate = self._WIN_FONTS / fname
            if candidate.is_file():
                return candidate
        return None

    def get(self, family: str, logical_size: int, bold: bool = True) -> pygame.font.Font:
        phys_px = max(10, int(round(logical_size * self.scale)))
        eff_family = family
        if family == "body" and bold:
            eff_family = "semibold"
        key = (eff_family, phys_px)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        ttf_path = self._resolve_ttf(eff_family)
        if ttf_path is not None:
            font = pygame.font.Font(str(ttf_path), phys_px)
        else:
            _, _, fallbacks, synth_bold = self._SPECS.get(eff_family, self._SPECS["body"])
            font = pygame.font.SysFont(fallbacks, phys_px, bold=(bold and synth_bold))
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
    """Create a seamless radial twilight vignette at native physical resolution."""
    gw, gh = max(2, width // 6), max(2, height // 6)
    ys, xs = np.mgrid[0:gh, 0:gw]
    nx = (xs / (gw - 1) - 0.5) * 2.0
    ny = (ys / (gh - 1) - 0.5) * 2.0
    r2 = np.clip(nx * nx * 0.85 + ny * ny * 1.05, 0.0, 1.5)
    t = np.clip((r2 - 0.14) / 1.15, 0.0, 1.0)
    smooth = t * t * (3.0 - 2.0 * t)

    rgba = np.empty((gh, gw, 4), dtype=np.uint8)
    rgba[..., 0] = np.round(11 - 6 * smooth).astype(np.uint8)
    rgba[..., 1] = np.round(18 - 10 * smooth).astype(np.uint8)
    rgba[..., 2] = np.round(36 - 18 * smooth).astype(np.uint8)
    rgba[..., 3] = np.round(118 + 98 * smooth).astype(np.uint8)

    small = pygame.image.frombuffer(np.ascontiguousarray(rgba), (gw, gh), "RGBA")
    return pygame.transform.smoothscale(small, (width, height)).convert_alpha()


def build_tech_grid_overlay(
    width: int, height: int, scaler: UIScaler = IDENTITY_SCALER
) -> pygame.Surface:
    """Clean studio AR ambient lighting + subtle micro-grid and minimalist corner ticks."""
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    step_px = scaler.px(44, minimum=24)
    dot_r = max(1, scaler.px(1, minimum=1))
    dot_col = (148, 210, 255, 18)
    for y in range(step_px, height - step_px // 2, step_px):
        for x in range(step_px, width - step_px // 2, step_px):
            pygame.draw.rect(surf, dot_col, pygame.Rect(x, y, dot_r, dot_r))

    # Smooth ambient studio spotlights (top-center cyan bloom behind title, bottom-right violet)
    for cx, cy, col, rad in (
        (width // 2, scaler.y(150), (34, 211, 238), scaler.px(340)),
        (width, height, (139, 92, 246), scaler.px(360)),
        (0, 0, (16, 185, 129), scaler.px(260)),
    ):
        for step in range(10, 0, -1):
            r = int(rad * (step / 10.0))
            a = int(2 + (10 - step) * 1.3)
            pygame.draw.circle(surf, (*col, a), (cx, cy), r)

    # Crisp bottom corner framing brackets
    b_col = (125, 211, 252, 68)
    m = scaler.px(22)
    arm = scaler.px(22)
    stroke = scaler.px(2, minimum=1)
    for (x, y, dx, dy) in (
        (m, height - m, arm, -arm),
        (width - m, height - m, -arm, -arm),
    ):
        pygame.draw.line(surf, b_col, (x, y), (x + dx, y), stroke)
        pygame.draw.line(surf, b_col, (x, y), (x, y + dy), stroke)

    # Minimalist side visor calibration hairlines
    line_col = (148, 163, 184, 34)
    cy = height // 2
    span = scaler.px(105)
    for x, inward in ((scaler.px(26), scaler.px(8)), (width - scaler.px(26), -scaler.px(8))):
        pygame.draw.line(surf, line_col, (x, cy - span), (x, cy + span), 1)
        pygame.draw.line(surf, (56, 189, 248, 95), (x, cy), (x + inward, cy), stroke)
    return surf


def _blur_region(surface: pygame.Surface, rect: pygame.Rect, factor: int = 14) -> pygame.Surface | None:
    """Two-stage smoothscale optical backdrop blur eliminating high-contrast stripe aliasing."""
    clipped = rect.clip(surface.get_rect())
    if clipped.width < 8 or clipped.height < 8:
        return None
    sub = surface.subsurface(clipped)
    mid_w = max(4, clipped.width // 4)
    mid_h = max(4, clipped.height // 4)
    tiny_w = max(2, clipped.width // factor)
    tiny_h = max(2, clipped.height // factor)
    stage1 = pygame.transform.smoothscale(sub, (mid_w, mid_h))
    stage2 = pygame.transform.smoothscale(stage1, (tiny_w, tiny_h))
    stage3 = pygame.transform.smoothscale(stage2, (mid_w, mid_h))
    blurred = pygame.transform.smoothscale(stage3, (clipped.width, clipped.height))
    if clipped.size == rect.size:
        return blurred
    padded = pygame.Surface(rect.size, pygame.SRCALPHA)
    padded.blit(blurred, (clipped.x - rect.x, clipped.y - rect.y))
    return padded


def draw_glass_panel(
    surface: pygame.Surface,
    rect: pygame.Rect,
    fill: tuple[int, ...] = (10, 17, 32, 182),
    border: tuple[int, ...] = (148, 163, 184, 92),
    border_width: int = 1,
    border_radius: int = 18,
    shadow: bool = True,
    blur: bool = True,
    accent_glow: tuple[int, int, int] | None = None,
    tech_corners: bool = False,
    scaler: UIScaler = IDENTITY_SCALER,
) -> pygame.Rect:
    """Draw a high-contrast frosted glassmorphic panel in physical display pixels."""
    p_rect = scaler.rect(rect)
    w, h = p_rect.width, p_rect.height
    if w <= 0 or h <= 0:
        return p_rect
    rad = scaler.px(border_radius, minimum=4)
    bw = scaler.px(border_width, minimum=1) if border_width > 0 else 0

    if shadow:
        pad = scaler.px(10)
        shadow_surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
        pygame.draw.rect(
            shadow_surf,
            (2, 6, 16, 125),
            pygame.Rect(pad - scaler.px(2), pad + scaler.px(3), w + scaler.px(4), h + scaler.px(4)),
            border_radius=rad + scaler.px(3),
        )
        if accent_glow is not None:
            pygame.draw.rect(
                shadow_surf,
                (*accent_glow, 46),
                pygame.Rect(pad - scaler.px(4), pad - scaler.px(4), w + scaler.px(8), h + scaler.px(8)),
                width=scaler.px(4, minimum=2),
                border_radius=rad + scaler.px(4),
            )
        surface.blit(shadow_surf, (p_rect.x - pad, p_rect.y - pad))

    panel = pygame.Surface((w, h), pygame.SRCALPHA)
    local_rect = panel.get_rect()

    if blur:
        backdrop = _blur_region(surface, p_rect, factor=max(12, scaler.px(12)))
        if backdrop is not None:
            panel.blit(backdrop, (0, 0))

    tint = pygame.Surface((w, h), pygame.SRCALPHA)
    tint.fill(fill)
    panel.blit(tint, (0, 0))

    # Subtle studio glass top highlight gradient
    sheen_h = max(4, int(h * 0.44))
    sheen = pygame.Surface((w, sheen_h), pygame.SRCALPHA)
    for row in range(sheen_h):
        a = int(24 * ((1.0 - row / sheen_h) ** 1.8))
        if a > 0:
            pygame.draw.line(sheen, (235, 245, 255, a), (0, row), (w - 1, row))
    panel.blit(sheen, (0, 0))

    mask = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), local_rect, border_radius=rad)
    panel.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)

    rim_pad = min(rad, w // 4)
    if w > 2 * rim_pad + 6:
        pygame.draw.line(panel, (255, 255, 255, 86), (rim_pad, 1), (w - rim_pad, 1), 1)

    if bw > 0:
        pygame.draw.rect(panel, border, local_rect, width=bw, border_radius=rad)

    if tech_corners:
        tc = (*(accent_glow or Colors.BLADE_P1_GLOW), 195)
        cpad = scaler.px(7)
        arm = min(scaler.px(11), w // 6, h // 4)
        sw = scaler.px(2, minimum=1)
        for (cx, cy, dx, dy) in (
            (cpad, cpad, arm, arm),
            (w - cpad - 1, cpad, -arm, arm),
            (cpad, h - cpad - 1, arm, -arm),
            (w - cpad - 1, h - cpad - 1, -arm, -arm),
        ):
            pygame.draw.line(panel, tc, (cx, cy), (cx + dx, cy), sw)
            pygame.draw.line(panel, tc, (cx, cy), (cx, cy + dy), sw)

    surface.blit(panel, p_rect.topleft)
    return p_rect


def draw_text_crisp(
    surface: pygame.Surface,
    font: pygame.font.Font,
    text: str,
    color: tuple[int, int, int],
    pos: tuple[int, int],
    anchor: str = "topleft",
    shadow_offset: int = 0,
    shadow_alpha: int = 135,
) -> pygame.Rect:
    """Render razor-sharp integer-aligned FreeType text without muddy multi-copy outlines."""
    main_surf = font.render(text, True, color)
    ix, iy = int(round(pos[0])), int(round(pos[1]))
    rect = main_surf.get_rect(**{anchor: (ix, iy)})
    if shadow_offset > 0:
        sh_surf = font.render(text, True, (2, 6, 16))
        sh_surf.set_alpha(shadow_alpha)
        surface.blit(sh_surf, (rect.x, rect.y + shadow_offset))
    surface.blit(main_surf, rect)
    return rect


def draw_text_outlined(
    surface: pygame.Surface,
    font: pygame.font.Font,
    text: str,
    color: tuple[int, int, int],
    pos: tuple[int, int],
    anchor: str = "topleft",
    outline_color: tuple[int, int, int] = Colors.TEXT_OUTLINE,
    outline_px: int = 2,
    scaler: UIScaler | None = None,
) -> pygame.Rect:
    """Render text over raw AR video feeds using a clean vertical drop shadow (or scaled outline)."""
    p = scaler.pt(pos) if scaler is not None else (int(round(pos[0])), int(round(pos[1])))
    if outline_px <= 1:
        off = 1 if scaler is None else scaler.px(1, minimum=1)
        return draw_text_crisp(surface, font, text, color, p, anchor=anchor, shadow_offset=off)

    main_surf = font.render(text, True, color)
    rect = main_surf.get_rect(**{anchor: p})
    opx = outline_px if scaler is None else scaler.px(outline_px, minimum=1)
    sh_surf = font.render(text, True, outline_color)
    sh_surf.set_alpha(175)
    surface.blit(sh_surf, (rect.x, rect.y + opx + 1))
    surface.blit(main_surf, rect)
    return rect


def wrap_text(
    font: pygame.font.Font, text: str, max_width: int, max_lines: int = 3
) -> list[str]:
    """Word-wrap text cleanly to fit within max_width physical pixels."""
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
    consumed = sum(len(line.split()) for line in lines) + len(current.split())
    if consumed < len(words):
        current = " ".join([current, *words[consumed:]])
    lines.append(current)
    return lines[:max_lines]


def _draw_thick_segment(
    surf: pygame.Surface,
    color: tuple[int, int, int, int],
    p1: tuple[int, int],
    p2: tuple[int, int],
    r1: float,
    r2: float,
) -> None:
    """Draw a smooth tapered capsule/trapezoid between p1 (radius r1) and p2 (radius r2) at any angle."""
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    length = math.hypot(dx, dy)
    if length > 0.5:
        nx = -dy / length
        ny = dx / length
        poly = [
            (p1[0] + nx * r1, p1[1] + ny * r1),
            (p2[0] + nx * r2, p2[1] + ny * r2),
            (p2[0] - nx * r2, p2[1] - ny * r2),
            (p1[0] - nx * r1, p1[1] - ny * r1),
        ]
        pygame.draw.polygon(surf, color, poly)
    ir2 = int(round(r2))
    if ir2 >= 1:
        pygame.draw.circle(surf, color, p2, ir2)


def draw_blade_trail(
    trail_surf: pygame.Surface,
    track: FingerTrack,
    glow_color: tuple[int, int, int],
    core_color: tuple[int, int, int],
    scaler: UIScaler = IDENTITY_SCALER,
) -> None:
    """Render a bold, thick, continuous tapered glowing blade line trailing behind the fingertip."""
    disp = track.display_pos or track.smooth_pos

    nodes: list[tuple[tuple[int, int], float]] = []
    for orb in track.tail_circles:
        if orb.base_radius <= 12.0 and abs(orb.vx) < 1e-3:
            continue
        life = max(0.0, 1.0 - orb.age / max(orb.lifetime, 1e-4))
        if life > 0.02:
            nodes.append((scaler.pt((orb.x, orb.y)), life))

    head_pt = scaler.pt(disp)
    if not nodes or nodes[-1][0] != head_pt:
        nodes.append((head_pt, 1.0))

    clean: list[tuple[tuple[int, int], float]] = []
    for pt, life in nodes:
        if not clean or clean[-1][0] != pt:
            clean.append((pt, life))
        else:
            clean[-1] = (pt, max(clean[-1][1], life))

    if len(clean) >= 2:
        m = len(clean)
        s = scaler.scale

        def _frac_at(idx: int) -> float:
            return (idx / (m - 1)) * clean[idx][1]

        # Pass 1: Wide outer neon bloom (~36 px logical diameter at head)
        for i in range(m - 1):
            f1, f2 = _frac_at(i), _frac_at(i + 1)
            f_mid = 0.5 * (f1 + f2)
            if f_mid <= 0.02:
                continue
            r1 = (1.5 + 16.5 * f1) * s
            r2 = (1.5 + 16.5 * f2) * s
            a_outer = int(24 + 78 * f_mid)
            _draw_thick_segment(trail_surf, (*glow_color, a_outer), clean[i][0], clean[i + 1][0], r1, r2)

        # Pass 2: Bold saturated blade body (~19 px logical diameter at head)
        for i in range(m - 1):
            f1, f2 = _frac_at(i), _frac_at(i + 1)
            f_mid = 0.5 * (f1 + f2)
            if f_mid <= 0.03:
                continue
            r1 = (1.0 + 8.5 * f1) * s
            r2 = (1.0 + 8.5 * f2) * s
            a_mid = int(75 + 170 * (f_mid ** 0.8))
            _draw_thick_segment(trail_surf, (*glow_color, a_mid), clean[i][0], clean[i + 1][0], r1, r2)

        # Pass 3: Thick white-hot inner katana core (~9.5 px logical diameter at head)
        for i in range(m - 1):
            f1, f2 = _frac_at(i), _frac_at(i + 1)
            f_mid = 0.5 * (f1 + f2)
            if f_mid <= 0.08:
                continue
            r1 = (0.6 + 4.2 * f1) * s
            r2 = (0.6 + 4.2 * f2) * s
            a_core = int(120 + 135 * f_mid)
            _draw_thick_segment(trail_surf, (*core_color, a_core), clean[i][0], clean[i + 1][0], r1, r2)

    # Matching bold fingertip glow under the reticle
    aura_r = scaler.px(20)
    aura_surf = pygame.Surface((aura_r * 2 + 4, aura_r * 2 + 4), pygame.SRCALPHA)
    ac = aura_r + 2
    pygame.draw.circle(aura_surf, (*glow_color, 95), (ac, ac), aura_r)
    trail_surf.blit(aura_surf, (head_pt[0] - ac, head_pt[1] - ac))


def draw_fingertip_reticle(
    screen: pygame.Surface,
    pos: tuple[float, float],
    glow_color: tuple[int, int, int],
    core_color: tuple[int, int, int],
    dwell_progress: float = 0.0,
    dwell_accent: tuple[int, int, int] | None = None,
    scaler: UIScaler = IDENTITY_SCALER,
) -> None:
    """Render topmost fingertip reticle + clockwise 360-deg dwell arc in physical display pixels."""
    cx, cy = scaler.pt(pos)
    pygame.draw.circle(screen, glow_color, (cx, cy), scaler.px(22), scaler.px(2, minimum=2))
    pygame.draw.circle(screen, core_color, (cx, cy), scaler.px(7, minimum=3))

    progress = max(0.0, min(1.0, dwell_progress))
    if progress > 0.005:
        arc_color = dwell_accent or glow_color
        radius = scaler.px(27)
        stroke = scaler.px(4, minimum=2)
        steps = max(6, int(round(56 * progress)))
        arc_pts: list[tuple[float, float]] = []
        for i in range(steps + 1):
            angle = -math.pi * 0.5 + (2.0 * math.pi * progress) * (i / steps)
            arc_pts.append((cx + radius * math.cos(angle), cy + radius * math.sin(angle)))
        pygame.draw.lines(screen, arc_color, False, arc_pts, stroke)
        pygame.draw.circle(
            screen, arc_color, (int(round(arc_pts[0][0])), int(round(arc_pts[0][1]))), stroke // 2
        )
        pygame.draw.circle(
            screen,
            Colors.TEXT_PRIMARY,
            (int(round(arc_pts[-1][0])), int(round(arc_pts[-1][1]))),
            scaler.px(3, minimum=2),
        )
