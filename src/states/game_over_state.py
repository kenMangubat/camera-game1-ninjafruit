"""Single-player Game Over screen with score count-up, stats, and 1.0s finger-dwell buttons."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src import config
from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.theme import (
    Colors,
    build_tech_grid_overlay,
    draw_blade_trail,
    draw_fingertip_reticle,
    draw_glass_panel,
    draw_text_crisp,
    ease_out_back,
    ease_out_cubic,
)

if TYPE_CHECKING:
    from src.app import GameApp


class GameOverState(BaseState):
    """Hands-free Single-Player Game Over summary screen."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.buttons: list[HoverButton] = [
            HoverButton(
                pygame.Rect(310, 470, 314, 88),
                label="PLAY AGAIN",
                subtitle="New Run",
                accent_color=Colors.ACCENT_PLAY,
                icon="play",
                action_id="play_again",
                border_radius=22,
            ),
            HoverButton(
                pygame.Rect(656, 470, 314, 88),
                label="MAIN MENU",
                subtitle="Title Screen",
                accent_color=Colors.HERO_ACCENT_CYAN,
                icon="back",
                action_id="menu",
                border_radius=22,
            ),
        ]
        self._tech_overlay = build_tech_grid_overlay(
            *self.app.screen.get_size(), scaler=self.app.scaler
        )
        self.final_score: int = 0
        self.best_score: int = 0
        self.is_new_best: bool = False
        self.fruits_sliced: int = 0
        self.max_combo: int = 1
        self.tier_reached: int = 1
        self.reason: str = "Out of Lives"
        self._elapsed: float = 0.0

    def on_display_resize(self) -> None:
        self._tech_overlay = build_tech_grid_overlay(
            *self.app.screen.get_size(), scaler=self.app.scaler
        )

    def on_enter(
        self,
        *,
        score: int = 0,
        previous_best: int = 0,
        fruits_sliced: int = 0,
        max_combo: int = 1,
        tier: int = 1,
        reason: str = "Out of Lives",
        **kwargs,
    ) -> None:
        self.final_score = int(score)
        self.is_new_best = self.final_score > int(previous_best) and self.final_score > 0
        self.best_score = max(self.final_score, int(previous_best))
        self.fruits_sliced = int(fruits_sliced)
        self.max_combo = max(1, int(max_combo))
        self.tier_reached = max(1, int(tier))
        self.reason = reason or "Out of Lives"
        self._elapsed = 0.0

        self.app.audio.set_bgm_ducked(False)
        for btn in self.buttons:
            btn.reset()

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        self._elapsed += dt

        primary = self.app.track_manager.get_primary_track()
        finger_pos = (primary.display_pos or primary.smooth_pos) if primary is not None else None

        confirming_btn = next((b for b in self.buttons if b.confirming), None)
        for btn in self.buttons:
            pos_arg = finger_pos if (confirming_btn is None or confirming_btn is btn) else None
            triggered = btn.update(pos_arg, dt)
            if btn.just_entered_hover:
                self.app.audio.play_hover_tick()
            if btn.just_confirmed:
                self.app.audio.play_button_confirm()
            if triggered:
                if btn.action_id == "play_again":
                    self.app.change_state("play_sp")
                else:
                    self.app.change_state("menu")
                return

    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        sc = self.app.scaler
        screen.blit(self._tech_overlay, (0, 0))

        enter_t = min(1.0, self._elapsed / 0.28)
        lift = int((1.0 - ease_out_back(enter_t)) * 18)

        card_logical = pygame.Rect(310, 106 + lift, 660, 334)
        p_card = draw_glass_panel(
            screen,
            card_logical,
            fill=(10, 17, 32, 192),
            border=(*Colors.ACCENT_DANGER, 165),
            border_width=2,
            border_radius=24,
            shadow=True,
            accent_glow=Colors.ACCENT_DANGER,
            tech_corners=True,
            scaler=sc,
        )

        # Header & defeat reason
        draw_text_crisp(
            screen,
            self.app.fonts.screen_header,
            "GAME OVER",
            Colors.ACCENT_DANGER,
            (p_card.centerx, p_card.y + sc.px(44)),
            anchor="center",
            shadow_offset=sc.px(2, minimum=1),
        )
        draw_text_crisp(
            screen,
            self.app.fonts.caption,
            self.reason,
            Colors.TEXT_BRIGHT_SECONDARY,
            (p_card.centerx, p_card.y + sc.px(88)),
            anchor="center",
        )

        # Animated count-up final score over 0.55s
        count_t = ease_out_cubic(min(1.0, self._elapsed / 0.55))
        shown_score = int(round(self.final_score * count_t))
        big_score_font = self.app.fonts.get("heavy", 58)
        draw_text_crisp(
            screen,
            big_score_font,
            f"{shown_score:,}",
            Colors.TEXT_PRIMARY,
            (p_card.centerx, p_card.y + sc.px(164)),
            anchor="center",
            shadow_offset=sc.px(3, minimum=2),
        )

        # 'NEW HIGH SCORE!' gold badge or 'FINAL SCORE' caption
        if self.is_new_best:
            nb_txt = self.app.fonts.eyebrow.render("NEW HIGH SCORE!", True, Colors.ACCENT_GOLD)
            cw = nb_txt.get_width() + sc.px(26)
            ch = nb_txt.get_height() + sc.px(8)
            chip = pygame.Surface((cw, ch), pygame.SRCALPHA)
            pygame.draw.rect(chip, (*Colors.ACCENT_GOLD, 38), chip.get_rect(), border_radius=ch // 2)
            pygame.draw.rect(chip, (*Colors.ACCENT_GOLD, 180), chip.get_rect(), width=1, border_radius=ch // 2)
            chip.blit(nb_txt, nb_txt.get_rect(center=chip.get_rect().center))
            screen.blit(chip, (p_card.centerx - cw // 2, p_card.y + sc.px(210)))
        else:
            draw_text_crisp(
                screen,
                self.app.fonts.eyebrow,
                "FINAL SCORE",
                Colors.TEXT_SECONDARY,
                (p_card.centerx, p_card.y + sc.px(220)),
                anchor="center",
            )

        # Subtle horizontal divider line inside card
        div_y = p_card.bottom - sc.px(78)
        pygame.draw.line(
            screen,
            (51, 65, 85),
            (p_card.x + sc.px(36), div_y),
            (p_card.right - sc.px(36), div_y),
            1,
        )

        # 3-Column Stat Breakdown
        stats = (
            ("FRUITS CUT", str(self.fruits_sliced), Colors.HERO_ACCENT_CYAN),
            ("BEST COMBO", f"{self.max_combo}x", Colors.ACCENT_GOLD),
            ("BEST SCORE", f"{self.best_score:,}", Colors.ACCENT_PLAY),
        )
        col_w = (p_card.width - sc.px(60)) // 3
        for idx, (st_label, st_val, st_col) in enumerate(stats):
            cx = p_card.x + sc.px(30) + col_w * idx + col_w // 2
            draw_text_crisp(
                screen,
                self.app.fonts.quiz_choice_sp,
                st_val,
                st_col,
                (cx, p_card.bottom - sc.px(48)),
                anchor="center",
            )
            draw_text_crisp(
                screen,
                self.app.fonts.eyebrow,
                st_label,
                Colors.TEXT_SECONDARY,
                (cx, p_card.bottom - sc.px(22)),
                anchor="center",
            )

        # Hands-free 1.0s dwell buttons
        for btn in self.buttons:
            btn.draw(screen, self.app.fonts, scaler=sc)

        draw_text_crisp(
            screen,
            self.app.fonts.pill_label,
            "Hold index finger 1s to select   •   Esc Main Menu",
            Colors.TEXT_BRIGHT_SECONDARY,
            sc.pt((config.SPLIT_X, 650)),
            anchor="center",
        )

        # Single-hand blade trail & reticle
        primary = self.app.track_manager.get_primary_track()
        if primary is not None:
            draw_blade_trail(
                effects_surf, primary, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE, scaler=sc
            )
            screen.blit(effects_surf, (0, 0))
            dwell_progress, dwell_accent = active_dwell_indicator(self.buttons)
            draw_fingertip_reticle(
                screen,
                primary.display_pos or primary.smooth_pos,
                Colors.BLADE_P1_GLOW,
                Colors.BLADE_P1_CORE,
                dwell_progress=dwell_progress,
                dwell_accent=dwell_accent,
                scaler=sc,
            )
