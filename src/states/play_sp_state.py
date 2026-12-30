"""Single-player gameplay state with 5s finger calibration, Score HUD, 3 Lives, and Game Over."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src import config
from src.core.arena import PlayerArena
from src.states.base_state import BaseState
from src.ui.calibration_gate import CalibrationGate
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.hud import draw_sp_hud
from src.ui.theme import Colors, draw_blade_trail, draw_fingertip_reticle, draw_glass_panel

if TYPE_CHECKING:
    from src.app import GameApp


class PlaySPState(BaseState):
    """Single-Player arcade mode: 5s calibration -> progressive waves, per-fruit score & 3 lives."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.arena: PlayerArena | None = None
        self.calibration_gate = CalibrationGate()
        self.menu_button = HoverButton(
            pygame.Rect(config.SCREEN_WIDTH - 150, config.SCREEN_HEIGHT - 58, 128, 42),
            label="MENU",
            accent_color=Colors.HERO_ACCENT_CYAN,
            icon="back",
            action_id="menu",
            ghost=True,
            border_radius=21,
            hysteresis_px=6,
        )

    @property
    def sandbox(self) -> PlayerArena | None:
        """Backwards-compatible alias for existing minimize/calibration tests."""
        return self.arena

    def on_display_resize(self) -> None:
        if self.arena is not None:
            self.arena.sprites = self.app.sprites

    def on_enter(self, **kwargs) -> None:
        self.arena = PlayerArena(
            pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT),
            sprites=self.app.sprites,
            max_lives=config.SP_START_LIVES,
            enable_bombs=False,  # Bombs & 10s trivia modal unlock in Phase 8
        )
        self.calibration_gate.reset()
        self.menu_button.reset()
        self.app.audio.set_bgm_ducked(False)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        assert self.arena is not None
        primary = self.app.track_manager.get_primary_track()
        finger_pos = (primary.display_pos or primary.smooth_pos) if primary is not None else None

        triggered = self.menu_button.update(finger_pos, dt)
        if self.menu_button.just_entered_hover:
            self.app.audio.play_hover_tick()
        if self.menu_button.just_confirmed:
            self.app.audio.play_button_confirm()
        if triggered:
            self.app.change_state("menu")
            return

        # 5-second finger detection & tracker calibration gate
        ready = self.calibration_gate.update(dt, primary, now_s, self.app.track_manager)
        if self.calibration_gate.just_ticked_second:
            self.app.audio.play_quiz_tick()
        if self.calibration_gate.just_completed:
            self.app.audio.play_button_confirm()
            self.app.track_manager.reset_all_slice_segments()
            return
        if not ready:
            return

        swipes = None
        if has_new_det:
            if primary is not None and primary.last_seen_s == now_s:
                swipes = [(primary.prev_slice_pos, primary.smooth_pos, primary.speed_px_s)]
            else:
                swipes = []

        prev_best = self.app.high_score
        self.arena.update(dt, swipes)

        for _ in range(min(self.arena.last_sliced_count, 3)):
            self.app.audio.play_cut()
        if self.arena.last_combo_count >= config.COMBO_MIN_COUNT:
            self.app.audio.play_combo()
        if self.arena.last_missed_count > 0:
            if self.arena.lives == 0:
                self.app.audio.play_quiz_wrong()
            else:
                self.app.audio.play_quiz_tick()

        if self.arena.is_eliminated:
            self.app.high_score = max(self.app.high_score, self.arena.score)
            self.app.change_state(
                "game_over",
                score=self.arena.score,
                previous_best=prev_best,
                fruits_sliced=self.arena.fruits_sliced,
                max_combo=self.arena.max_combo,
                tier=self.arena.tier,
                reason=self.arena.defeat_reason,
            )

    def _draw_corner_legend(self, screen: pygame.Surface) -> None:
        sc = self.app.scaler
        screen_hint = "F11 Windowed" if self.app.fullscreen else "F11 Fullscreen"
        mute_hint = "M Unmute" if self.app.audio.muted else "M Mute"
        text = f"Esc Menu   •   {screen_hint}   •   F10 Minimize   •   {mute_hint}"
        txt_surf = self.app.fonts.pill_label.render(text, True, Colors.TEXT_BRIGHT_SECONDARY)
        logical_w = int(round((txt_surf.get_width() + sc.px(28)) / sc.scale))
        p_rect = draw_glass_panel(
            screen,
            pygame.Rect(22, config.SCREEN_HEIGHT - 54, logical_w, 36),
            fill=(10, 17, 32, 152),
            border=(148, 163, 184, 72),
            border_width=1,
            border_radius=18,
            shadow=False,
            scaler=sc,
        )
        screen.blit(txt_surf, txt_surf.get_rect(center=p_rect.center))

    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        assert self.arena is not None
        sc = self.app.scaler

        if self.calibration_gate.is_complete:
            self.arena.draw(screen, effects_surf, self.app.fonts, now_s, scaler=sc)

        # Top Score & 3-Lives HUD cards
        draw_sp_hud(screen, self.app.fonts, self.arena, self.app.high_score, scaler=sc)

        # 5-second Calibration card (or brief 'SLICE!' burst)
        self.calibration_gate.draw(screen, self.app.fonts, now_s, scaler=sc)

        # Single-hand blade trail
        primary = self.app.track_manager.get_primary_track()
        if primary is not None:
            draw_blade_trail(
                effects_surf, primary, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE, scaler=sc
            )
        screen.blit(effects_surf, (0, 0))

        # Quiet bottom-corner controls
        self.menu_button.draw(
            screen, self.app.fonts, scaler=sc, label_font=self.app.fonts.btn_compact
        )
        self._draw_corner_legend(screen)

        if primary is not None:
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
