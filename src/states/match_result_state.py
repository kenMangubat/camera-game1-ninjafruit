"""Score comparison and hands-free rematches after a duel."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random

import pygame

from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.hud import DUEL_COLORS, DUEL_CORES, draw_crown
from src.ui.theme import Colors, draw_fingertip_reticle, draw_glass_panel, draw_text_crisp


@dataclass(frozen=True)
class MatchStats:
    score: int
    fruits: int
    combo: int
    defused: int
    status: str


class MatchResultState(BaseState):
    def __init__(self, app):
        super().__init__(app)
        self.buttons = [
            HoverButton(pygame.Rect(310, 475, 315, 86), "REMATCH", Colors.ACCENT_1V1,
                        icon="duel", action_id="play_1v1"),
            HoverButton(pygame.Rect(655, 475, 315, 86), "MAIN MENU", Colors.HERO_ACCENT_CYAN,
                        icon="back", action_id="menu"),
        ]

    def on_enter(self, *, arenas, **kwargs):
        stats = []
        for arena in arenas:
            status = "SURVIVED 60s"
            if arena.lives == 0:
                status = "OUT OF LIVES"
            elif arena.is_eliminated:
                status = "KNOCKED OUT BY BOMB"
            stats.append(MatchStats(arena.score, arena.fruits_sliced, arena.max_combo,
                                    arena.bombs_defused, status))
        self.stats = tuple(stats)
        a, b = self.stats
        self.winner = 0 if a.score == b.score else 1 if a.score > b.score else 2
        self.headline = f"PLAYER {self.winner} WINS!" if self.winner else "IT'S A TIE!"
        self.color = DUEL_COLORS[self.winner - 1] if self.winner else Colors.ACCENT_GOLD
        self.elapsed = 0.0
        self.app.audio.play_combo()
        self.app.audio.set_bgm_ducked(False)
        for button in self.buttons:
            button.reset()
        palette = (self.color, Colors.ACCENT_GOLD) if self.winner else DUEL_COLORS
        rng = random.Random()
        self.confetti = [
            (rng.uniform(0, 1280), rng.uniform(-420, 0), rng.uniform(-94, 94),
             rng.uniform(115, 350), rng.choice(palette)) for _ in range(110)
        ]

    def handle_event(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.change_state("menu")

    def update(self, dt, now_s, has_new_det):
        self.elapsed += dt
        tracks = self.app.track_manager.tracks
        pending = next((b for b in self.buttons if b.confirming), None)
        for button in self.buttons:
            if pending and button is not pending:
                continue
            pos = next((t.dwell_pos for t in tracks if button.contains(t.dwell_pos)), None)
            triggered = button.update_camera(pos, dt)
            if button.just_entered_hover:
                self.app.audio.play_hover_tick()
            if button.just_confirmed:
                self.app.audio.play_button_confirm()
                return
            if triggered:
                self.app.change_state(button.action_id)
                return

    def render(self, screen, effects_surf, now_s):
        sc, fonts = self.app.scaler, self.app.fonts
        t = self.elapsed
        if t < 5:
            for x, y, vx, vy, color in self.confetti:
                px, py = x + vx*t + 12*math.sin(5*t+x), y + vy*t + 55*t*t
                if 0 < py < 720:
                    angle = x + 6*t
                    pygame.draw.line(screen, color, sc.pt((px, py)),
                                     sc.pt((px+10*math.cos(angle), py+10*math.sin(angle))), sc.px(4))
        draw_glass_panel(screen, pygame.Rect(305, 50, 670, 105), fill=(9, 16, 34, 220),
                         border=(*self.color, 175), accent_glow=self.color, border_radius=32, scaler=sc)
        draw_text_crisp(screen, fonts.screen_header, self.headline, self.color,
                        sc.pt((640, 101)), "center", shadow_offset=sc.px(3))
        if self.winner:
            draw_crown(screen, sc, 375, 102)
            draw_crown(screen, sc, 905, 102)
        for side, result in enumerate(self.stats):
            cx = 402 + 475*side
            won = self.winner == side+1
            color = DUEL_COLORS[side]
            draw_glass_panel(screen, pygame.Rect(cx-212, 185, 425, 250), fill=(10, 18, 34, 226),
                             border=(*color, 220), border_width=3, border_radius=26,
                             accent_glow=Colors.ACCENT_GOLD if won else color, scaler=sc)
            draw_text_crisp(screen, fonts.quiz_choice_1v1, f"PLAYER {side+1}", color,
                            sc.pt((cx, 218)), "center")
            if won:
                pygame.draw.rect(screen, Colors.ACCENT_GOLD, sc.rect(pygame.Rect(cx+81, 202, 107, 31)),
                                 border_radius=sc.px(15))
                draw_text_crisp(screen, fonts.eyebrow, "WINNER", (30, 23, 12),
                                sc.pt((cx+134, 217)), "center")
            draw_text_crisp(screen, fonts.screen_header, f"{result.score:,}", Colors.TEXT_PRIMARY,
                            sc.pt((cx, 271)), "center")
            for offset, label, value in (
                (-127, "FRUITS", result.fruits), (0, "COMBO", f"{result.combo}x"),
                (127, "DEFUSED", result.defused),
            ):
                draw_text_crisp(screen, fonts.eyebrow, label, Colors.TEXT_BRIGHT_SECONDARY,
                                sc.pt((cx+offset, 326)), "center")
                draw_text_crisp(screen, fonts.quiz_choice_sp, str(value), color,
                                sc.pt((cx+offset, 355)), "center")
            status_color = Colors.ACCENT_PLAY if result.status.startswith("SURVIVED") else (255, 148, 148)
            draw_text_crisp(screen, fonts.btn_compact, result.status, status_color,
                            sc.pt((cx, 401)), "center")
        for button in self.buttons:
            button.draw(screen, fonts, scaler=sc)
        draw_text_crisp(screen, fonts.caption, "Either player can hold a button for 1 second",
                        Colors.TEXT_BRIGHT_SECONDARY, sc.pt((640, 604)), "center")
        for track in self.app.track_manager.tracks:
            side = int(track.smooth_pos[0] >= 640)
            hovered = [b for b in self.buttons if b.contains(track.dwell_pos)]
            progress, accent = active_dwell_indicator(hovered)
            draw_fingertip_reticle(screen, track.smooth_pos, DUEL_COLORS[side], DUEL_CORES[side],
                                    dwell_progress=progress, dwell_accent=accent, scaler=sc)
