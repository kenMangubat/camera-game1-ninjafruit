"""1.0 s finger-dwell button with decay and progress ring. See UI_DESIGN.md 5.2. (Task 5)"""
from __future__ import annotations

from typing import Sequence

import pygame

from src import config
from src.ui.theme import Colors, FontBook, draw_text_outlined, wrap_text


class HoverButton:
    """Hands-free webcam button triggered by dwelling an index finger for 1.0 second."""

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
        action_id: str = "",
        dwell_s: float = config.HOVER_DWELL_S,
        warmup_s: float = config.HOVER_WARMUP_S,
        coyote_decay: float = config.HOVER_COYOTE_DECAY,
        hysteresis_px: int = config.HOVER_HYSTERESIS_PX,
        border_radius: int = 16,
    ) -> None:
        self.rect = pygame.Rect(rect)
        self.label = label
        self.subtitle = subtitle
        self.accent_color = accent_color
        self.icon = icon  # "play" | "duel" | "exit" | "back" | ""
        self.badge_letter = badge_letter  # "A" | "B" | "C" | "D" | ""
        self.action_id = action_id or label.lower().replace(" ", "_")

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

    def reset(self, warmup_s: float | None = None) -> None:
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

    def update(self, finger_pos: tuple[float, float] | None, dt: float) -> bool:
        """Advance dwell/decay timers. Returns True once the 0.15s confirm flash finishes."""
        self.just_entered_hover = False
        self.just_confirmed = False

        if self.confirming:
            self.scale = 1.06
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
            if self.progress >= 1.0:
                self.confirming = True
                self.confirm_timer = self.CONFIRM_FLASH_S
                self.just_confirmed = True
                self.scale = 1.06
                return False
        else:
            self.progress = max(0.0, self.progress - dt * self.coyote_decay)

        target_scale = 1.03 if (self.hovered or self.progress > 0.05) else 1.0
        self.scale += (target_scale - self.scale) * min(1.0, dt * 18.0)
        return False

    def _draw_icon(self, surf: pygame.Surface, cx: int, cy: int, color: tuple[int, int, int]) -> None:
        if self.icon == "play":
            pts = [(cx - 8, cy - 11), (cx - 8, cy + 11), (cx + 12, cy)]
            pygame.draw.polygon(surf, color, pts)
        elif self.icon == "duel":
            # Stylized split-screen twin bars
            pygame.draw.rect(surf, Colors.BLADE_P1_GLOW, pygame.Rect(cx - 13, cy - 10, 9, 20), border_radius=3)
            pygame.draw.rect(surf, Colors.BLADE_P2_GLOW, pygame.Rect(cx + 4, cy - 10, 9, 20), border_radius=3)
            pygame.draw.line(surf, Colors.TEXT_PRIMARY, (cx, cy - 12), (cx, cy + 12), 2)
        elif self.icon == "exit":
            pygame.draw.line(surf, color, (cx - 9, cy - 9), (cx + 9, cy + 9), 4)
            pygame.draw.line(surf, color, (cx + 9, cy - 9), (cx - 9, cy + 9), 4)
        elif self.icon == "back":
            pts = [(cx + 8, cy - 10), (cx - 10, cy), (cx + 8, cy + 10)]
            pygame.draw.polygon(surf, color, pts)

    def draw(
        self,
        surface: pygame.Surface,
        fonts: FontBook,
        *,
        label_font: pygame.font.Font | None = None,
        override_border: tuple[int, int, int] | None = None,
        override_fill: tuple[int, int, int, int] | None = None,
    ) -> None:
        w = max(1, int(round(self.rect.width * self.scale)))
        h = max(1, int(round(self.rect.height * self.scale)))
        draw_rect = pygame.Rect(0, 0, w, h)
        draw_rect.center = self.rect.center

        # Soft drop shadow
        shadow = pygame.Surface((w + 10, h + 10), pygame.SRCALPHA)
        pygame.draw.rect(
            shadow,
            (4, 7, 15, 115),
            pygame.Rect(0, 0, w + 2, h + 2),
            border_radius=self.border_radius + 2,
        )
        surface.blit(shadow, (draw_rect.x - 1, draw_rect.y + 5))

        btn_surf = pygame.Surface((w, h), pygame.SRCALPHA)
        local_rect = btn_surf.get_rect()

        if override_fill is not None:
            base_fill = override_fill
        elif self.confirming:
            base_fill = (
                min(255, self.accent_color[0] + 60),
                min(255, self.accent_color[1] + 60),
                min(255, self.accent_color[2] + 60),
                235,
            )
        elif self.hovered or self.progress > 0.0:
            base_fill = Colors.PANEL_GLASS_HOVER
        else:
            base_fill = Colors.PANEL_GLASS

        pygame.draw.rect(btn_surf, base_fill, local_rect, border_radius=self.border_radius)

        # Sweeping left-to-right progress fill clipped cleanly to the rounded rectangle
        if self.progress > 0.005 and not self.confirming:
            fill_w = max(1, int(round(w * self.progress)))
            fill_layer = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(
                fill_layer,
                (*self.accent_color, 98),
                pygame.Rect(0, 0, fill_w, h),
            )
            mask = pygame.Surface((w, h), pygame.SRCALPHA)
            pygame.draw.rect(mask, (255, 255, 255, 255), local_rect, border_radius=self.border_radius)
            fill_layer.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            btn_surf.blit(fill_layer, (0, 0))

        # Left 6 px vertical accent bar clipped inside rounded corners
        accent_bar = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(accent_bar, (*self.accent_color, 255), pygame.Rect(0, 0, 7, h))
        mask_bar = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(mask_bar, (255, 255, 255, 255), local_rect, border_radius=self.border_radius)
        accent_bar.blit(mask_bar, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
        btn_surf.blit(accent_bar, (0, 0))

        # Crisp border
        if override_border is not None:
            border_col = override_border
            border_w = 3
        elif self.confirming:
            border_col = Colors.TEXT_PRIMARY
            border_w = 3
        elif self.hovered or self.progress > 0.0:
            border_col = self.accent_color
            border_w = 3
        else:
            border_col = Colors.PANEL_BORDER
            border_w = 2
        pygame.draw.rect(btn_surf, border_col, local_rect, width=border_w, border_radius=self.border_radius)

        # Icon or Quiz choice badge (A/B/C/D)
        font_main = label_font or fonts.btn_primary
        text_left = 24
        if self.badge_letter:
            badge_r = 18
            badge_cx = 34
            badge_cy = h // 2
            pygame.draw.circle(btn_surf, (*self.accent_color, 55), (badge_cx, badge_cy), badge_r)
            pygame.draw.circle(btn_surf, self.accent_color, (badge_cx, badge_cy), badge_r, 2)
            letter_surf = fonts.badge_label.render(self.badge_letter, True, Colors.TEXT_PRIMARY)
            btn_surf.blit(letter_surf, letter_surf.get_rect(center=(badge_cx, badge_cy)))
            text_left = 64
        elif self.icon:
            self._draw_icon(btn_surf, 40, h // 2, self.accent_color)
            text_left = 70

        # Text rendering (centered for menu/action buttons, left-wrapped for quiz choice badges)
        if self.badge_letter:
            max_w = max(40, w - text_left - 16)
            lines = wrap_text(font_main, self.label, max_w, max_lines=2)
            line_h = font_main.get_linesize()
            total_h = line_h * len(lines)
            y = (h - total_h) // 2
            for line in lines:
                draw_text_outlined(
                    btn_surf,
                    font_main,
                    line,
                    Colors.TEXT_PRIMARY,
                    (text_left, y),
                    anchor="topleft",
                    outline_px=1,
                )
                y += line_h
        elif self.subtitle:
            title_surf = font_main.render(self.label, True, Colors.TEXT_PRIMARY)
            sub_surf = fonts.badge_label.render(self.subtitle, True, Colors.TEXT_SECONDARY)
            block_h = title_surf.get_height() + sub_surf.get_height() + 2
            top_y = (h - block_h) // 2
            cx = (text_left + w - 18) // 2 if self.icon else w // 2
            draw_text_outlined(
                btn_surf, font_main, self.label, Colors.TEXT_PRIMARY, (cx, top_y), anchor="midtop", outline_px=2
            )
            btn_surf.blit(sub_surf, sub_surf.get_rect(midtop=(cx, top_y + title_surf.get_height() + 2)))
        else:
            cx = (text_left + w - 18) // 2 if self.icon else w // 2
            draw_text_outlined(
                btn_surf, font_main, self.label, Colors.TEXT_PRIMARY, (cx, h // 2), anchor="center", outline_px=2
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
