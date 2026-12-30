"""Timed bomb question for one arena, with full and split-screen layouts."""
import math

import pygame

from src import config
from src.audio.audio_manager import AudioManager
from src.data.question_bank import Question, TOPICS
from src.ui.hover_button import HoverButton
from src.ui.theme import Colors, FontBook, UIScaler, draw_glass_panel, draw_text_crisp, wrap_text


class QuizOverlay:
    def __init__(self, question: Question, viewport: pygame.Rect):
        self.question = question
        self.viewport = viewport.copy()
        self.compact = viewport.width <= config.SPLIT_X
        self.warmup = config.HOVER_WARMUP_S
        self.remaining = config.QUIZ_DURATION_S
        self.selected: int | None = None
        self.feedback_s = 0.0
        self.failure_reason = ""
        self.buttons = []
        for i, choice in enumerate(question.choices):
            row, col = divmod(i, 2)
            if self.compact:
                rect = pygame.Rect(60 + col * 270, 314 + row * 100, 250, 84)
            else:
                rect = pygame.Rect(290 + col * 362, 326 + row * 106, 338, 88)
            self.buttons.append(HoverButton(
                rect.move(viewport.topleft), choice, Colors.HERO_ACCENT_CYAN,
                badge_letter="ABCD"[i], warmup_s=0,
            ))

    def update(self, dt: float, finger_pos: tuple[float, float] | None, audio: AudioManager) -> bool:
        """Return True only after the answer reveal finishes."""
        if self.feedback_s > 0:
            self.feedback_s -= dt
            return self.feedback_s <= 1e-9

        guard = min(self.warmup, dt)
        self.warmup -= guard
        dt -= guard
        if dt <= 1e-9:
            return False

        dt = min(dt, self.remaining)
        before = self.remaining
        self.remaining = max(0.0, before - dt)
        for i, button in enumerate(self.buttons):
            button.update_camera(finger_pos, dt)
            if button.just_entered_hover:
                audio.play_hover_tick()
            # Commit at the dwell threshold, without consuming extra time for a flash.
            if button.just_confirmed:
                self.selected = i
                break

        if self.selected is None and self.remaining > 1e-9:
            if any(self.remaining <= n < before for n in (3, 2, 1)):
                audio.play_quiz_tick()
            return False

        for button in self.buttons:
            button.reset()
        if self.selected == self.question.answer_index:
            self.feedback_s = config.QUIZ_RESUME_BEAT_S
            audio.play_quiz_correct()
        else:
            self.failure_reason = ("BOMB TIMER EXPIRED" if self.selected is None
                                   else "BOMB DETONATED — WRONG ANSWER")
            self.feedback_s = config.QUIZ_FAIL_REVEAL_S
            audio.play_quiz_wrong()
        return False

    def draw(self, screen: pygame.Surface, fonts: FontBook, sc: UIScaler) -> None:
        old_clip = screen.get_clip()
        view = sc.rect(self.viewport)
        screen.set_clip(view.clip(old_clip))
        try:
            elapsed = config.HOVER_WARMUP_S - self.warmup
            if elapsed < 0.35:
                amplitude = 10 * sc.scale * (1 - elapsed / 0.35)
                screen.scroll(round(amplitude * math.sin(105 * elapsed)),
                              round(amplitude * math.sin(81 * elapsed)))
            shade = pygame.Surface(view.size)
            shade.fill((9, 13, 22))
            shade.set_alpha(185)
            screen.blit(shade, view)
            self._draw_card(screen, fonts, sc)
        finally:
            screen.set_clip(old_clip)

    def _draw_card(self, screen: pygame.Surface, fonts: FontBook, sc: UIScaler) -> None:
        compact = self.compact
        card = pygame.Rect(36, 128, 568, 476) if compact else pygame.Rect(250, 115, 780, 490)
        card.move_ip(self.viewport.topleft)
        inset = 24 if compact else 40
        left, right = card.left + inset, card.right - inset
        color = Colors.ACCENT_PLAY
        if self.remaining <= 3:
            color = Colors.ACCENT_DANGER
        elif self.remaining <= 5:
            color = Colors.ACCENT_GOLD
        message = "Hold your finger over an answer for 1 second"
        if self.feedback_s > 0:
            if self.failure_reason:
                color = Colors.ACCENT_DANGER
                message = "Time's up!" if self.selected is None else "Wrong answer!"
                message += f"   Correct answer: {'ABCD'[self.question.answer_index]}"
            else:
                color = Colors.ACCENT_PLAY
                message = "DEFUSED!"

        draw_glass_panel(screen, card, fill=(11, 20, 37, 238), border=(*color, 165),
                         accent_glow=color, border_radius=26, scaler=sc)
        draw_text_crisp(screen, fonts.eyebrow, "DEFUSE THE BOMB", Colors.ACCENT_GOLD,
                        sc.pt((left, card.top + 23)), "midleft")
        prompt = fonts.quiz_prompt_1v1 if compact else fonts.quiz_prompt_sp
        draw_text_crisp(screen, prompt, TOPICS[self.question.topic], Colors.TEXT_PRIMARY,
                        sc.pt((left, card.top + 49)), "midleft")
        draw_text_crisp(screen, fonts.hud_clock, f"{self.remaining:04.1f}s", color,
                        sc.pt((right, card.top + 38)), "midright")
        bar = sc.rect(pygame.Rect(left, card.top + 73, right - left, 6))
        pygame.draw.rect(screen, Colors.PANEL_BORDER, bar, border_radius=bar.height)
        bar.width = round(bar.width * self.remaining / config.QUIZ_DURATION_S)
        pygame.draw.rect(screen, color, bar, border_radius=bar.height)

        lines = wrap_text(prompt, self.question.question, sc.px(right - left))
        mid_y = (card.top + 79 + self.buttons[0].rect.top) / 2
        for i, line in enumerate(lines):
            y = sc.y(mid_y) + (i - (len(lines) - 1) / 2) * prompt.get_linesize()
            draw_text_crisp(screen, prompt, line, Colors.TEXT_PRIMARY,
                            (sc.x(card.centerx), round(y)), "center")

        for i, button in enumerate(self.buttons):
            border = fill = None
            if self.feedback_s > 0:
                if i == self.question.answer_index:
                    border, fill = Colors.ACCENT_PLAY, (6, 88, 68, 248)
                elif i == self.selected:
                    border, fill = Colors.ACCENT_DANGER, (121, 26, 41, 248)
            button.draw(screen, fonts, scaler=sc, override_border=border, override_fill=fill,
                        label_font=fonts.quiz_choice_1v1 if compact else fonts.quiz_choice_sp)
        draw_text_crisp(screen, prompt if self.feedback_s else fonts.caption, message,
                        color if self.feedback_s else Colors.TEXT_BRIGHT_SECONDARY,
                        sc.pt((card.centerx, card.bottom - 42)), "center")
