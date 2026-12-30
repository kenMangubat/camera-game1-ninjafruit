"""Split-screen 1v1 gameplay state. Phase 5 placeholder; full 1v1 duel built in Task 9."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src import config
from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.theme import (
    Colors,
    draw_blade_trail,
    draw_fingertip_reticle,
    draw_glass_panel,
    draw_text_crisp,
)

if TYPE_CHECKING:
    from src.app import GameApp


class Play1v1State(BaseState):
    """Temporary Phase 5 placeholder so selecting 1V1 from Menu navigates cleanly."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.menu_button = HoverButton(
            pygame.Rect(460, 440, 360, 84),
            label="MAIN MENU",
            accent_color=Colors.ACCENT_1V1,
            icon="back",
            action_id="menu",
        )

    def on_enter(self, **kwargs) -> None:
        self.menu_button.reset()

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        primary = self.app.track_manager.get_primary_track()
        finger_pos = (primary.display_pos or primary.smooth_pos) if primary is not None else None
        triggered = self.menu_button.update(finger_pos, dt)
        if self.menu_button.just_entered_hover:
            self.app.audio.play_hover_tick()
        if self.menu_button.just_confirmed:
            self.app.audio.play_button_confirm()
        if triggered:
            self.app.change_state("menu")

    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        sc = self.app.scaler
        card = pygame.Rect(310, 175, 660, 215)
        draw_glass_panel(
            screen,
            card,
            border=(*Colors.ACCENT_1V1, 180),
            border_width=2,
            border_radius=22,
            accent_glow=Colors.ACCENT_1V1,
            tech_corners=True,
            scaler=sc,
        )
        draw_text_crisp(
            screen,
            self.app.fonts.screen_header,
            "1V1 SPLIT-SCREEN",
            Colors.BLADE_P2_GLOW,
            sc.pt((config.SPLIT_X, 242)),
            anchor="center",
            shadow_offset=sc.px(2, minimum=1),
        )
        draw_text_crisp(
            screen,
            self.app.fonts.quiz_choice_sp,
            "60-Second Split-Screen Duel arrives in Phase 9.",
            Colors.TEXT_PRIMARY,
            sc.pt((config.SPLIT_X, 308)),
            anchor="center",
        )
        draw_text_crisp(
            screen,
            self.app.fonts.caption,
            "Hold your finger over MAIN MENU for 1 second to return.",
            Colors.TEXT_BRIGHT_SECONDARY,
            sc.pt((config.SPLIT_X, 350)),
            anchor="center",
        )

        self.menu_button.draw(screen, self.app.fonts, scaler=sc)

        primary = self.app.track_manager.get_primary_track()
        if primary is not None:
            draw_blade_trail(
                effects_surf, primary, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE, scaler=sc
            )
            screen.blit(effects_surf, (0, 0))
            dwell_progress, dwell_accent = active_dwell_indicator([self.menu_button])
            draw_fingertip_reticle(
                screen,
                primary.display_pos or primary.smooth_pos,
                Colors.BLADE_P1_GLOW,
                Colors.BLADE_P1_CORE,
                dwell_progress=dwell_progress,
                dwell_accent=dwell_accent,
                scaler=sc,
            )
