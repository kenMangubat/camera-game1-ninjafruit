"""1.0 s studio frosted-glass finger-dwell button rendered at native physical pixels."""
from __future__ import annotations

import math
from typing import Sequence

import pygame

from src import config
from src.ui.theme import (
    Colors,
    FontBook,
    IDENTITY_SCALER,
    UIScaler,
    _blur_region,
    draw_text_crisp,
    wrap_text,
)


class HoverButton:
    """Hands-free webcam frosted-glass button triggered by dwelling an index finger for 1.0 second."""

    CONFIRM_FLASH_S = 0.15

    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        accent_color: tuple[int, int, int],
        *,
        subtitle: str = "",
        icon: str = "",
        badge_letter: str = "",
        tech_tag: str = "",
        action_id: str = "",
        ghost: bool = False,
        dwell_s: float = config.HOVER_DWELL_S,
        warmup_s: float = config.HOVER_WARMUP_S,
        coyote_decay: float = config.HOVER_COYOTE_DECAY,
        hysteresis_px: int = config.HOVER_HYSTERESIS_PX,
        border_radius: int = 20,
    ) -> None:
        self.rect = pygame.Rect(rect)
        self.label = label
        self.subtitle = subtitle
        self.accent_color = accent_color
        self.icon = icon  # "play" | "duel" | "exit" | "back" | ""
        self.badge_letter = badge_letter  # "A" | "B" | "C" | "D" | ""
        self.tech_tag = tech_tag
        self.action_id = action_id or label.lower().replace(" ", "_")
        self.ghost = ghost

        self.dwell_s = max(0.05, float(dwell_s))
        self.warmup_s = max(0.0, float(warmup_s))
        self.coyote_decay = max(0.0, float(coyote_decay))
        self.hysteresis_px = max(0, int(hysteresis_px))
        self.border_radius = border_radius

        self.progress: float = 0.0
        self.hovered: bool = False
        self.just_entered_hover: bool = False
        self.just_confirmed: bool = False
        self.confirming: bool = False
        self.confirm_timer: float = 0.0
        self.warmup_remaining: float = self.warmup_s
        self.scale: float = 1.0
        self.enabled: bool = True
        self._missing_s = 0.0

    def reset(self, warmup_s: float | None = None) -> None:
        self._missing_s = 0.0
        self.progress = 0.0
        self.hovered = False
        self.just_entered_hover = False
        self.just_confirmed = False
        self.confirming = False
        self.confirm_timer = 0.0
        self.warmup_remaining = self.warmup_s if warmup_s is None else max(0.0, warmup_s)
        self.scale = 1.0

    def contains(self, pos: tuple[float, float] | None) -> bool:
        if pos is None or not self.enabled:
            return False
        hit_rect = (
            self.rect.inflate(2 * self.hysteresis_px, 2 * self.hysteresis_px)
            if self.hovered
            else self.rect
        )
        return hit_rect.collidepoint(pos)

    def update_camera(self, finger_pos: tuple[float, float] | None, dt: float) -> bool:
        """Pause an in-progress hold briefly when the camera loses the finger."""
        if finger_pos is None and self.hovered and not self.confirming:
            self._missing_s += dt
            if self._missing_s <= config.HOVER_DROPOUT_GRACE_S:
                self.just_entered_hover = self.just_confirmed = False
                return False
        else:
            self._missing_s = 0.0
        return self.update(finger_pos, dt)

    def update(self, finger_pos: tuple[float, float] | None, dt: float) -> bool:
        """Advance dwell/decay timers. Returns True once the 0.15s confirm flash finishes."""
        self.just_entered_hover = False
        self.just_confirmed = False

        if self.confirming:
            self.scale = 1.04
            self.confirm_timer -= dt
            if self.confirm_timer <= 0.0:
                self.confirming = False
                self.confirm_timer = 0.0
                return True
            return False

        if self.warmup_remaining > 0.0:
            self.warmup_remaining = max(0.0, self.warmup_remaining - dt)
            if self.warmup_remaining < 1e-9:
                self.warmup_remaining = 0.0
            self.hovered = False
            self.progress = 0.0
            self.scale += (1.0 - self.scale) * min(1.0, dt * 18.0)
            return False

        was_hovered = self.hovered
        is_inside = self.contains(finger_pos)
        self.hovered = is_inside

        if is_inside:
            if not was_hovered:
                self.just_entered_hover = True
            self.progress = min(1.0, self.progress + dt / self.dwell_s)
            if self.progress >= 1.0 - 1e-9:
                self.progress = 1.0
                self.confirming = True
                self.confirm_timer = self.CONFIRM_FLASH_S
                self.just_confirmed = True
                self.scale = 1.04
                return False
        else:
            self.progress = max(0.0, self.progress - dt * self.coyote_decay)

        target_scale = 1.022 if (self.hovered or self.progress > 0.05) else 1.0
        self.scale += (target_scale - self.scale) * min(1.0, dt * 18.0)
        return False

    def _draw_icon_orb(
        self,
        surf: pygame.Surface,
        cx: int,
        cy: int,
        orb_r: int,
        active: bool,
        scaler: UIScaler,
    ) -> None:
        ring_w = scaler.px(2, minimum=2)
        pygame.draw.circle(surf, (*self.accent_color, 72 if active else 42), (cx, cy), orb_r)
        pygame.draw.circle(
            surf,
            (*self.accent_color, 235 if active else 165),
            (cx, cy),
            orb_r,
            ring_w,
        )
        glyph_col = Colors.TEXT_PRIMARY if active else self.accent_color

        if self.icon == "play":
            dx1 = scaler.px(5)
            dx2 = scaler.px(10)
            dy = scaler.px(9)
            pts = [(cx - dx1, cy - dy), (cx - dx1, cy + dy), (cx + dx2, cy)]
            pygame.draw.polygon(surf, glyph_col, pts)
        elif self.icon == "duel":
            bw = scaler.px(7, minimum=4)
            bh = scaler.px(17, minimum=10)
            gap = scaler.px(4, minimum=2)
            rad = scaler.px(3, minimum=2)
            pygame.draw.rect(
                surf,
                Colors.BLADE_P1_GLOW,
                pygame.Rect(cx - gap - bw, cy - bh // 2, bw, bh),
                border_radius=rad,
            )
            pygame.draw.rect(
                surf,
                Colors.BLADE_P2_GLOW,
                pygame.Rect(cx + gap, cy - bh // 2, bw, bh),
                border_radius=rad,
            )
            pygame.draw.line(
                surf,
                Colors.TEXT_PRIMARY,
                (cx, cy - bh // 2 - scaler.px(2)),
                (cx, cy + bh // 2 + scaler.px(2)),
                scaler.px(2, minimum=1),
            )
        elif self.icon == "exit":
            pr = scaler.px(8, minimum=5)
            sw = scaler.px(3, minimum=2)
            steps = 28
            arc_pts: list[tuple[float, float]] = []
            # Clockwise from +38 deg past 12 o'clock around to -38 deg before 12 o'clock
            for i in range(steps + 1):
                deg = -52.0 + 284.0 * (i / steps)
                a = math.radians(deg)
                arc_pts.append((cx + pr * math.cos(a), cy + scaler.px(1) + pr * math.sin(a)))
            pygame.draw.lines(surf, glyph_col, False, arc_pts, sw)
            pygame.draw.line(
                surf,
                glyph_col,
                (cx, cy - pr - scaler.px(3)),
                (cx, cy - scaler.px(1)),
                sw,
            )
        elif self.icon == "back":
            # Crisp integer-aligned geometric chevron ‹ (never blurry!)
            arm = scaler.px(5, minimum=4)
            sw = scaler.px(2.5, minimum=2)
            pts = [(cx + arm // 2, cy - arm), (cx - arm // 2 - 1, cy), (cx + arm // 2, cy + arm)]
            pygame.draw.lines(surf, glyph_col, False, pts, sw)

    def draw(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        *,
        scaler: UIScaler = IDENTITY_SCALER,
        label_font: pygame.font.Font | None = None,
        override_border: tuple[int, int, int] | None = None,
        override_fill: tuple[int, int, int, int] | None = None,
    ) -> None:
        base_phys = scaler.rect(self.rect)
        w = max(2, int(round(base_phys.width * self.scale)))
        h = max(2, int(round(base_phys.height * self.scale)))
        draw_rect = pygame.Rect(0, 0, w, h)
        draw_rect.center = base_phys.center
        rad = scaler.px(self.border_radius, minimum=6)

        active = self.hovered or self.progress > 0.02 or self.confirming

        # Soft ambient drop shadow & neon hover bloom
        if not self.ghost or active:
            spad = scaler.px(10)
            shadow = pygame.Surface((w + spad * 2, h + spad * 2), pygame.SRCALPHA)
            pygame.draw.rect(
                shadow,
                (2, 6, 16, 125 if not self.ghost else 90),
                pygame.Rect(
                    spad - scaler.px(2),
                    spad + scaler.px(3),
                    w + scaler.px(4),
                    h + scaler.px(4),
                ),
                border_radius=rad + scaler.px(3),
            )
            if active:
                glow_a = 120 if self.confirming else int(52 + 60 * self.progress)
                pygame.draw.rect(
                    shadow,
                    (*self.accent_color, glow_a),
                    pygame.Rect(
                        spad - scaler.px(4),
                        spad - scaler.px(4),
                        w + scaler.px(8),
                        h + scaler.px(8),
                    ),
                    width=scaler.px(4, minimum=2),
                    border_radius=rad + scaler.px(4),
                )
            surface.blit(shadow, (draw_rect.x - spad, draw_rect.y - spad))

        btn_surf = pygame.Surface((w, h), pygame.SRCALPHA)
        local_rect = btn_surf.get_rect()

        # 1. Real two-stage frosted glass backdrop blur (active on ghost pills too so text stays crisp!)
        blurred = _blur_region(surface, draw_rect, factor=max(12, scaler.px(12)))
        if blurred is not None:
            btn_surf.blit(blurred, (0, 0))

        # 2. High-clarity obsidian glass tint (guarantees >14:1 contrast over bright webcam curtains)
        if override_fill is not None:
            tint_col = override_fill
        elif self.confirming:
            tint_col = (
                min(255, self.accent_color[0] + 55),
                min(255, self.accent_color[1] + 55),
                min(255, self.accent_color[2] + 55),
                226,
            )
        elif self.ghost and not active:
            tint_col = (10, 17, 32, 162)
        elif active:
            tint_col = (16, 28, 52, 192)
        else:
            tint_col = (10, 18, 34, 182)

        tint_layer = pygame.Surface((w, h), pygame.SRCALPHA)
        tint_layer.fill(tint_col)
        btn_surf.blit(tint_layer, (0, 0))

        # 3. Studio glass top specular reflection sheen
        sheen_h = max(4, int(h * 0.44))
        sheen = pygame.Surface((w, sheen_h), pygame.SRCALPHA)
        peak_a = 36 if active else (16 if self.ghost else 24)
        for row in range(sheen_h):
            a = int(peak_a * ((1.0 - row / sheen_h) ** 1.7))
            if a > 0:
                pygame.draw.line(sheen, (235, 245, 255, a), (0, row), (w - 1, row))
        btn_surf.blit(sheen, (0, 0))

        # 4. Sweeping energy progress fill with luminous leading laser edge
        if self.progress > 0.005 and not self.confirming:
            fill_w = max(2, int(round(w * self.progress)))
            fill_layer = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(fill_layer, (*self.accent_color, 88), pygame.Rect(0, 0, fill_w, h))
            beam_w = scaler.px(3, minimum=2)
            pygame.draw.line(
                fill_layer, (*self.accent_color, 240), (fill_w - 1, 0), (fill_w - 1, h), beam_w
            )
            pygame.draw.line(
                fill_layer, (255, 255, 255, 210), (fill_w - 1, 2), (fill_w - 1, h - 2), 1
            )
            btn_surf.blit(fill_layer, (0, 0))

        # 5. Bottom glowing progress bar track
        if not self.ghost or active:
            track_h = scaler.px(3, minimum=2)
            pygame.draw.rect(
                btn_surf,
                (*self.accent_color, 58 if not active else 96),
                pygame.Rect(0, h - track_h, w, track_h),
            )
            if self.progress > 0.005:
                prog_w = max(2, int(round(w * (1.0 if self.confirming else self.progress))))
                pygame.draw.rect(
                    btn_surf,
                    (*self.accent_color, 255),
                    pygame.Rect(0, h - track_h, prog_w, track_h),
                )

        # Clip glass layers cleanly to rounded corners
        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), local_rect, border_radius=rad)
        btn_surf.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)

        # Top glass rim specular line
        rim_pad = min(rad, w // 4)
        if w > 2 * rim_pad + 6:
            pygame.draw.line(
                btn_surf,
                (255, 255, 255, 96 if active else (52 if self.ghost else 78)),
                (rim_pad, 1),
                (w - rim_pad, 1),
                1,
            )

        # 6. Crisp outer border
        if override_border is not None:
            border_col: tuple[int, ...] = (*override_border, 255)
            border_w = scaler.px(2, minimum=2)
        elif self.confirming:
            border_col = (255, 255, 255, 255)
            border_w = scaler.px(2, minimum=2)
        elif active:
            border_col = (*self.accent_color, 240)
            border_w = scaler.px(2, minimum=2)
        elif self.ghost:
            border_col = (*self.accent_color, 105)
            border_w = scaler.px(1.5, minimum=1)
        else:
            border_col = (*self.accent_color, 128)
            border_w = scaler.px(1.5, minimum=1)
        pygame.draw.rect(btn_surf, border_col, local_rect, width=border_w, border_radius=rad)

        # 7. Crisp pill tag (top-right) or live % readout while filling
        is_tall_card = self.rect.height >= 68 and not self.ghost
        if is_tall_card and not self.badge_letter and (self.tech_tag or active):
            show_pct = active and self.progress > 0.02
            tag_text = (
                f"{int(round((1.0 if self.confirming else self.progress) * 100))}%"
                if show_pct
                else self.tech_tag
            )
            if tag_text:
                t_font = fonts.mono_small if show_pct else fonts.eyebrow
                t_col = Colors.TEXT_PRIMARY if show_pct else self.accent_color
                t_surf = t_font.render(tag_text, True, t_col)
                chip_pad_x = scaler.px(10)
                chip_pad_y = scaler.px(4)
                chip_w = t_surf.get_width() + chip_pad_x * 2
                chip_h = t_surf.get_height() + chip_pad_y * 2
                chip_rect = pygame.Rect(
                    w - chip_w - scaler.px(14), scaler.px(12), chip_w, chip_h
                )
                pygame.draw.rect(
                    btn_surf,
                    (*self.accent_color, 52 if show_pct else 30),
                    chip_rect,
                    border_radius=chip_h // 2,
                )
                pygame.draw.rect(
                    btn_surf,
                    (*self.accent_color, 170 if show_pct else 95),
                    chip_rect,
                    width=1,
                    border_radius=chip_h // 2,
                )
                btn_surf.blit(t_surf, t_surf.get_rect(center=chip_rect.center))

        # 8. Icon orb / quiz letter badge + razor-sharp un-outlined typography
        font_main = label_font or (fonts.btn_compact if self.ghost else fonts.btn_primary)
        text_left = scaler.px(22)

        if self.badge_letter:
            badge_r = scaler.px(18)
            badge_cx = scaler.px(34)
            badge_cy = h // 2
            pygame.draw.circle(btn_surf, (*self.accent_color, 64), (badge_cx, badge_cy), badge_r)
            pygame.draw.circle(
                btn_surf, self.accent_color, (badge_cx, badge_cy), badge_r, scaler.px(2, minimum=2)
            )
            letter_surf = fonts.pill_label.render(self.badge_letter, True, Colors.TEXT_PRIMARY)
            btn_surf.blit(letter_surf, letter_surf.get_rect(center=(badge_cx, badge_cy)))
            text_left = scaler.px(64)
        elif self.icon:
            if self.ghost:
                # Clean chevron without cluttered orb ring for compact corner pill
                chev_cx = scaler.px(22)
                arm = scaler.px(5, minimum=4)
                sw = scaler.px(2.4, minimum=2)
                c_col = Colors.TEXT_PRIMARY if active else self.accent_color
                pts = [
                    (chev_cx + arm // 2, h // 2 - arm),
                    (chev_cx - arm // 2 - 1, h // 2),
                    (chev_cx + arm // 2, h // 2 + arm),
                ]
                pygame.draw.lines(btn_surf, c_col, False, pts, sw)
                text_left = scaler.px(36)
            else:
                orb_r = scaler.px(23 if self.rect.height >= 90 else 18)
                orb_cx = scaler.px(24) + orb_r
                self._draw_icon_orb(btn_surf, orb_cx, h // 2, orb_r, active, scaler)
                text_left = orb_cx + orb_r + scaler.px(18)

        label_color = (
            (235, 242, 250) if (self.ghost and not active) else Colors.TEXT_PRIMARY
        )

        if self.badge_letter:
            max_w = max(scaler.px(40), w - text_left - scaler.px(16))
            lines = wrap_text(font_main, self.label, max_w, max_lines=2)
            line_h = font_main.get_linesize()
            y = (h - line_h * len(lines)) // 2
            for line in lines:
                draw_text_crisp(btn_surf, font_main, line, label_color, (text_left, y))
                y += line_h
        elif self.subtitle:
            title_surf = font_main.render(self.label, True, label_color)
            sub_surf = fonts.card_subtitle.render(
                self.subtitle, True, Colors.TEXT_BRIGHT_SECONDARY
            )
            gap = scaler.px(3)
            block_h = title_surf.get_height() + sub_surf.get_height() + gap
            top_y = (h - block_h) // 2
            draw_text_crisp(
                btn_surf,
                font_main,
                self.label,
                label_color,
                (text_left, top_y),
                shadow_offset=scaler.px(2, minimum=1),
            )
            btn_surf.blit(sub_surf, (text_left, top_y + title_surf.get_height() + gap))
        elif self.ghost and self.icon:
            cx = (text_left + w - scaler.px(10)) // 2
            draw_text_crisp(
                btn_surf,
                font_main,
                self.label,
                label_color,
                (cx, h // 2),
                anchor="center",
            )
        else:
            cx = (text_left + w - scaler.px(16)) // 2 if self.icon else w // 2
            draw_text_crisp(
                btn_surf,
                font_main,
                self.label,
                label_color,
                (cx, h // 2),
                anchor="center",
                shadow_offset=scaler.px(2, minimum=1),
            )

        surface.blit(btn_surf, draw_rect.topleft)


def active_dwell_indicator(
    buttons: Sequence[HoverButton],
) -> tuple[float, tuple[int, int, int] | None]:
    """Return (max_progress, accent_color) among hovered/filling buttons for the fingertip ring."""
    best_progress = 0.0
    best_accent: tuple[int, int, int] | None = None
    for btn in buttons:
        p = 1.0 if btn.confirming else btn.progress
        if p > best_progress:
            best_progress = p
            best_accent = btn.accent_color
    return best_progress, best_accent
