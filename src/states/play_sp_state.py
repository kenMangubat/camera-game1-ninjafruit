"""Single-player gameplay state with 5s finger calibration, Score HUD, 3 Lives, and Game Over."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src import config
from src.core.arena import PlayerArena
from src.data.question_bank import QuestionBank
from src.states.base_state import BaseState
from src.ui.calibration_gate import CalibrationGate
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.hud import draw_sp_hud
from src.ui.quiz_overlay import QuizOverlay
from src.ui.theme import Colors, draw_blade_trail, draw_fingertip_reticle, draw_glass_panel

if TYPE_CHECKING:
    from src.app import GameApp


class PlaySPState(BaseState):
    """Single-Player arcade mode: 5s calibration -> progressive waves, per-fruit score & 3 lives."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.arena: PlayerArena | None = None
        self.questions = QuestionBank()
        self.quiz: QuizOverlay | None = None
        self.calibration_gate = CalibrationGate()
        self.menu_button = HoverButton(
            pygame.Rect(config.SCREEN_WIDTH // 2 - 90, 30, 180, 60),
            label="MENU",
            accent_color=Colors.HERO_ACCENT_CYAN,
            icon="back",
            action_id="menu",
            ghost=True,
            border_radius=30,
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
            enable_bombs=True,
        )
        self.calibration_gate.reset()
        self._tracking_started = False
        self._tracking_lost_s = 0.0
        self.app.set_finger_calibration(True)
        self.menu_button.reset()
        self.app.audio.set_bgm_ducked(False)

    def on_exit(self) -> None:
        self.app.set_finger_calibration(False)
        self.quiz = None
        self.app.audio.set_bgm_ducked(False)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        assert self.arena is not None
        primary = self.app.track_manager.get_primary_track()
        finger_pos = primary.dwell_pos if primary is not None else None

        if self.quiz is not None:
            if self.quiz.update(dt, finger_pos, self.app.audio):
                self.arena.finish_quiz(self.quiz.failure_reason)
                self.quiz = None
                self.app.audio.set_bgm_ducked(False)
                self.app.track_manager.reset_all_slice_segments()
                if self.arena.is_eliminated:
                    self._game_over()
            return

        triggered = self.menu_button.update_camera(finger_pos, dt)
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
            self._tracking_started = True
            self.app.set_finger_calibration(False)
            self.app.audio.play_button_confirm()
            self.app.track_manager.reset_all_slice_segments()
            return
        if not ready:
            return

        if self.arena.sub_state == "running":
            if finger_pos is not None:
                self._tracking_started = True
                if self._tracking_lost_s >= config.SWIPE_RECOVERY_S:
                    self.arena.miss_grace_s = config.TRACKING_RESUME_GRACE_S
                self._tracking_lost_s = 0.0
            elif self._tracking_started:
                # Keep fruit and its previous collision position where the player
                # last saw them. A confirmed return may still finish the swipe.
                self._tracking_lost_s += dt
                if not self.app.frame_swipes:
                    return
                dt = 0.0  # Resolve earlier real movements but freeze falling fruit.

        swipes = self.app.frame_swipes or None
        if has_new_det and swipes is None:
            if primary is not None and primary.last_seen_s == now_s:
                swipes = [(primary.prev_slice_pos, primary.smooth_pos, primary.speed_px_s)]
            elif primary is None:
                swipes = []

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

        if self.arena.sub_state == "quiz_paused":
            self.quiz = QuizOverlay(self.questions.draw(self.arena.score), self.arena.viewport)
            self.menu_button.reset()
            self.app.track_manager.reset_all_slice_segments()
            self.app.audio.play_explosion()
            self.app.audio.set_bgm_ducked(True)
        elif self.arena.is_eliminated:
            self._game_over()

    def _game_over(self) -> None:
        assert self.arena is not None
        prev_best = self.app.high_score
        self.app.high_score = max(prev_best, self.arena.score)
        self.app.change_state(
            "game_over",
            score=self.arena.score,
            previous_best=prev_best,
            fruits_sliced=self.arena.fruits_sliced,
            max_combo=self.arena.max_combo,
            bombs_defused=self.arena.bombs_defused,
            tier=self.arena.tier,
            reason=self.arena.defeat_reason,
        )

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

        if self._tracking_lost_s >= config.TRACKING_PAUSE_NOTICE_S:
            panel = draw_glass_panel(
                screen, pygame.Rect(390, 285, 500, 126),
                fill=(10, 18, 34, 235), border=(*Colors.ACCENT_GOLD, 180), scaler=sc,
            )
            for text, font, color, offset in (
                ("Tracking paused", self.app.fonts.quiz_prompt_sp, Colors.ACCENT_GOLD, -19),
                ("Show your index finger to resume", self.app.fonts.caption, Colors.TEXT_PRIMARY, 20),
            ):
                label = font.render(text, True, color)
                center = panel.centerx, panel.centery + round(offset * sc.scale)
                screen.blit(label, label.get_rect(center=center))

        # Single-hand blade trail
        primary = self.app.track_manager.get_primary_track()
        if primary is not None and self.quiz is None:
            draw_blade_trail(
                effects_surf, primary, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE, scaler=sc
            )
        screen.blit(effects_surf, (0, 0))

        if self.quiz is not None:
            self.quiz.draw(screen, self.app.fonts, sc)
            buttons = self.quiz.buttons
        else:
            self.menu_button.draw(
                screen, self.app.fonts, scaler=sc, label_font=self.app.fonts.btn_compact
            )
            buttons = [self.menu_button]

        if primary is not None:
            dwell_progress, dwell_accent = active_dwell_indicator(buttons)
            if self.arena.bomb_grace_s > 0:
                pygame.draw.circle(screen, Colors.BLADE_P1_GLOW,
                                   sc.pt(primary.display_pos or primary.smooth_pos),
                                   sc.px(30), sc.px(2))
            draw_fingertip_reticle(
                screen,
                primary.smooth_pos if self.quiz or self.menu_button.hovered
                else (primary.display_pos or primary.smooth_pos),
                Colors.BLADE_P1_GLOW,
                Colors.BLADE_P1_CORE,
                dwell_progress=dwell_progress,
                dwell_accent=dwell_accent,
                scaler=sc,
            )
