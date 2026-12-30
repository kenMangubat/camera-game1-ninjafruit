"""Single-player gameplay state. Phase 5 sandbox stub; replaced with full PlayerArena in Task 7."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src import config
from src.core.sandbox import SlicingSandbox
from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.theme import Colors, draw_blade_trail, draw_fingertip_reticle, draw_text_outlined

if TYPE_CHECKING:
    from src.app import GameApp


class PlaySPState(BaseState):
    """Temporary Phase 5 sandbox play state (replaced by PlayerArena + HUD in Task 7)."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.sandbox: SlicingSandbox | None = None
        self.menu_button = HoverButton(
            pygame.Rect(1020, 140, 150, 56),
            label="MENU",
            accent_color=Colors.BLADE_P1_GLOW,
            icon="back",
            action_id="menu",
        )

    def on_enter(self, **kwargs) -> None:
        self.sandbox = SlicingSandbox(pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
        self.menu_button.reset()
        self.app.audio.set_bgm_ducked(False)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        assert self.sandbox is not None
        primary = self.app.track_manager.get_primary_track()
        finger_pos = primary.smooth_pos if primary is not None else None

        triggered = self.menu_button.update(finger_pos, dt)
        if self.menu_button.just_entered_hover:
            self.app.audio.play_hover_tick()
        if self.menu_button.just_confirmed:
            self.app.audio.play_button_confirm()
        if triggered:
            self.app.change_state("menu")
            return

        swipes = None
        if has_new_det:
            swipes = [
                (t.prev_slice_pos, t.smooth_pos, t.speed_px_s)
                for t in self.app.track_manager.tracks
                if t.last_seen_s == now_s
            ]
        self.sandbox.update(dt, swipes)
        for _ in range(min(self.sandbox.last_sliced_count, 3)):
            self.app.audio.play_cut()
        if self.sandbox.last_combo_count >= config.COMBO_MIN_COUNT:
            self.app.audio.play_combo()

    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        assert self.sandbox is not None
        self.sandbox.draw(screen, effects_surf, now_s)

        active_tracks = self.app.track_manager.tracks
        for track in active_tracks:
            draw_blade_trail(effects_surf, track, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE)
        screen.blit(effects_surf, (0, 0))

        self.menu_button.draw(screen, self.app.fonts, label_font=self.app.fonts.quiz_choice_sp)
        draw_text_outlined(
            screen,
            self.app.fonts.caption,
            "Sandbox Mode (Full SP HUD & Bombs in Phases 7–8)  •  Hold MENU 1s or press Esc",
            Colors.TEXT_SECONDARY,
            (config.SPLIT_X, config.SCREEN_HEIGHT - 28),
            anchor="center",
            outline_px=1,
        )

        primary = self.app.track_manager.get_primary_track()
        dwell_progress, dwell_accent = active_dwell_indicator([self.menu_button])
        for track in active_tracks:
            is_primary = primary is not None and track.track_id == primary.track_id
            draw_fingertip_reticle(
                screen,
                track.smooth_pos,
                Colors.BLADE_P1_GLOW,
                Colors.BLADE_P1_CORE,
                dwell_progress=dwell_progress if is_primary else 0.0,
                dwell_accent=dwell_accent if is_primary else None,
            )
