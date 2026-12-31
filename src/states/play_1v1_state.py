"""One webcam, two independent arenas, one 60-second clock."""
from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING

import pygame

from src import config
from src.core.arena import PlayerArena
from src.core.spawner import MatchWaveSeed
from src.data.question_bank import QuestionBank
from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.hud import DUEL_COLORS, DUEL_CORES, draw_duel_hud
from src.ui.quiz_overlay import QuizOverlay
from src.ui.theme import Colors, draw_blade_trail, draw_fingertip_reticle, draw_glass_panel, draw_text_crisp

if TYPE_CHECKING:
    from src.app import GameApp


class Play1v1State(BaseState):
    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.menu_button = HoverButton(
            pygame.Rect(500, 510, 280, 68), "MAIN MENU", Colors.HERO_ACCENT_CYAN,
            icon="back", action_id="menu", ghost=True,
        )
        self.questions = (QuestionBank(), QuestionBank())
        self.arenas = ()

    def on_enter(self, **kwargs) -> None:
        self.app.track_manager.begin_duel()
        self.app.audio.set_bgm_ducked(False)
        self.menu_button.reset()
        schedule = MatchWaveSeed.generate(random.getrandbits(64))
        self.arenas = tuple(
            PlayerArena(pygame.Rect(side * 640, 0, 640, 720), sprites=self.app.sprites,
                        schedule=schedule)
            for side in range(2)
        )
        self.left_arena, self.right_arena = self.arenas
        self.quizzes: list[QuizOverlay | None] = [None, None]
        self.swipes = ([], [])
        self.phase = "ready"
        self.ready_s = 0.0
        self.missing_s = 0.0
        self.countdown_s = 3.0
        self.remaining_s = config.MATCH_1V1_DURATION_S
        self.double_ko_s = 0.0

    def on_exit(self) -> None:
        self.app.audio.set_bgm_ducked(False)
        self.quizzes = [None, None]
        for track in self.app.track_manager.tracks:
            track.duel_side = None

    def on_display_resize(self) -> None:
        for arena in self.arenas:
            arena.sprites = self.app.sprites

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def capture_swipes(self) -> None:
        """Collect each camera reading before another one overwrites the segment."""
        if self.phase != "playing":
            return
        tracks = self.app.track_manager.get_1v1_tracks()
        for side, track in enumerate(tracks):
            if track is None or not track.observed or self.arenas[side].sub_state != "running":
                continue
            bounds = self.arenas[side].viewport
            if not bounds.left <= track.prev_slice_pos[0] < bounds.right:
                track.reset_slice_segment()
                track.tail_circles.clear()
                continue
            margin = config.DIVIDER_MARGIN_PX
            start, end = track.get_clamped_segment(bounds.left + margin, bounds.right - margin)
            self.swipes[side].append((start, end, track.speed_px_s))

    def _prepare(self, dt, tracks) -> None:
        if self.phase == "ready":
            finger = next((t.dwell_pos for t in tracks if t and self.menu_button.contains(t.dwell_pos)), None)
            if self.menu_button.update_camera(finger, dt):
                self.app.change_state("menu")
                return
            if self.menu_button.just_entered_hover:
                self.app.audio.play_hover_tick()
            if self.menu_button.just_confirmed:
                self.app.audio.play_button_confirm()
            ready = all(t and t.observed for t in tracks) and not self.menu_button.hovered
            self.ready_s = self.ready_s + dt if ready else 0.0
            if self.ready_s >= 0.4:
                self.phase = "countdown"
                self.app.audio.play_quiz_tick()
            return

        self.missing_s = 0.0 if all(t and t.observed for t in tracks) else self.missing_s + dt
        if self.missing_s > 0.45:
            self.phase = "ready"
            self.ready_s = self.missing_s = 0.0
            self.countdown_s = 3.0
            self.menu_button.reset()
            return
        previous = math.ceil(self.countdown_s)
        self.countdown_s = max(0.0, self.countdown_s - dt)
        if self.countdown_s <= 1e-8:
            self.phase = "playing"
            self.app.track_manager.reset_all_slice_segments()
            self.app.audio.play_button_confirm()
        elif math.ceil(self.countdown_s) < previous:
            self.app.audio.play_quiz_tick()

    def _update_side(self, side, track, dt, has_new_det) -> None:
        arena = self.arenas[side]
        if arena.is_eliminated:
            return
        audio = self.app.audio
        quiz = self.quizzes[side]
        if quiz is not None:
            if quiz.update(dt, track.dwell_pos if track else None, audio):
                arena.finish_quiz(quiz.failure_reason)
                self.quizzes[side] = None
                if track:
                    track.reset_slice_segment()
                    track.tail_circles.clear()
            return
        arena.update(dt, self.swipes[side] if has_new_det else None,
                     track.trail_segments() if track else ())
        for _ in range(min(3, arena.last_sliced_count)):
            audio.play_cut()
        if arena.last_combo_count:
            audio.play_combo()
        if arena.last_missed_count:
            if arena.lives:
                audio.play_quiz_tick()
            else:
                audio.play_quiz_wrong()
        if arena.sub_state == "quiz_paused":
            self.quizzes[side] = QuizOverlay(self.questions[side].draw(arena.score), arena.viewport)
            audio.play_explosion()
            if track:
                track.reset_slice_segment()

    def _finish(self) -> None:
        # Time up cancels unanswered questions. Preserve already committed answers
        # even if their colored reveal has not finished.
        for arena, quiz in zip(self.arenas, self.quizzes):
            if quiz and quiz.feedback_s > 0:
                arena.finish_quiz(quiz.failure_reason)
        self.app.change_state("match_result", arenas=self.arenas)

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        tracks = self.app.track_manager.get_1v1_tracks(lock_sides=self.phase != "ready")
        if self.phase != "playing":
            self._prepare(dt, tracks)
            return
        # Physics uses a capped dt. Keep the match clock honest on slow draws.
        clock_dt = max(dt, self.app.clock.get_time() / 1000)
        self.remaining_s = max(0.0, self.remaining_s - clock_dt)
        if self.remaining_s <= 1e-8:
            self._finish()
            return
        if has_new_det and not any(self.swipes):
            self.capture_swipes()
        for side, track in enumerate(tracks):
            self._update_side(side, track, dt, has_new_det)
            self.swipes[side].clear()
        ducked = any(self.quizzes)
        if self.app.audio.bgm_ducked != ducked:
            self.app.audio.set_bgm_ducked(ducked)
        if all(a.is_eliminated for a in self.arenas):
            self.double_ko_s += clock_dt
            if self.double_ko_s >= 1.0 - 1e-8:
                self._finish()

    def render(self, screen, effects_surf, now_s):
        sc, fonts = self.app.scaler, self.app.fonts
        tracks = self.app.track_manager.get_1v1_tracks(lock_sides=self.phase != "ready")
        for side, (arena, track) in enumerate(zip(self.arenas, tracks)):
            if not arena.is_eliminated:
                arena.draw(screen, effects_surf, fonts, now_s, scaler=sc)
            if track and self.phase == "playing" and arena.sub_state == "running":
                effects_surf.set_clip(sc.rect(arena.viewport))
                draw_blade_trail(effects_surf, track, DUEL_COLORS[side], DUEL_CORES[side], scaler=sc)
                effects_surf.set_clip(None)
        screen.blit(effects_surf, (0, 0))

        for side, (arena, track) in enumerate(zip(self.arenas, tracks)):
            cx = arena.viewport.centerx
            color = DUEL_COLORS[side]
            if self.quizzes[side]:
                self.quizzes[side].draw(screen, fonts, sc)
            elif arena.is_eliminated:
                shade = pygame.Surface(sc.rect(arena.viewport).size)
                shade.fill((25, 10, 18))
                shade.set_alpha(185)
                screen.blit(shade, sc.rect(arena.viewport))
                draw_glass_panel(screen, pygame.Rect(cx-222, 278, 444, 156),
                                 border=(*Colors.ACCENT_DANGER, 190), scaler=sc)
                draw_text_crisp(screen, fonts.btn_primary, "KNOCKED OUT!", Colors.ACCENT_DANGER,
                                sc.pt((cx, 330)), "center")
                draw_text_crisp(screen, fonts.quiz_choice_1v1, f"SCORE LOCKED   •   {arena.score}",
                                Colors.TEXT_PRIMARY, sc.pt((cx, 382)), "center")
            elif self.phase == "ready":
                ready = track is not None and track.observed
                draw_glass_panel(screen, pygame.Rect(cx-230, 215, 460, 215),
                                 border=(*color, 180), accent_glow=color, scaler=sc)
                draw_text_crisp(screen, fonts.btn_compact, f"PLAYER {side+1}", color,
                                sc.pt((cx, 258)), "center")
                draw_text_crisp(screen, fonts.btn_primary, "READY" if ready else "Raise a finger",
                                Colors.TEXT_PRIMARY, sc.pt((cx, 317)), "center")
                hint = "Keep your hand on this side" if ready else "Point your index finger on this side"
                draw_text_crisp(screen, fonts.quiz_choice_1v1, hint, Colors.TEXT_BRIGHT_SECONDARY,
                                sc.pt((cx, 378)), "center")

        draw_duel_hud(screen, fonts, self.arenas, self.remaining_s, now_s, sc)
        if self.phase == "ready":
            self.menu_button.draw(screen, fonts, scaler=sc)
        elif self.phase == "countdown" or self.remaining_s > config.MATCH_1V1_DURATION_S - 0.45:
            text = str(math.ceil(self.countdown_s)) if self.phase == "countdown" else "SLICE!"
            draw_glass_panel(screen, pygame.Rect(495, 265, 290, 165), fill=(8, 15, 29, 248),
                             border=(*Colors.ACCENT_GOLD, 200), border_radius=35, scaler=sc)
            draw_text_crisp(screen, fonts.hero_title, text, Colors.ACCENT_GOLD, sc.pt((640, 343)), "center")

        for side, track in enumerate(tracks):
            if not track or self.arenas[side].is_eliminated:
                continue
            quiz = self.quizzes[side]
            buttons = quiz.buttons if quiz else [self.menu_button] if self.phase == "ready" else []
            progress, accent = active_dwell_indicator(buttons)
            if self.phase == "playing":
                screen.set_clip(sc.rect(self.arenas[side].viewport))
            draw_fingertip_reticle(screen, track.smooth_pos, DUEL_COLORS[side], DUEL_CORES[side],
                                    dwell_progress=progress, dwell_accent=accent, scaler=sc)
            screen.set_clip(None)
