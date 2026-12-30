"""Guided, resumable local webcam training with the production camera pipeline."""
from __future__ import annotations

import json
import math
import time

import pygame

from src import config
from src.states.base_state import BaseState
from src.ui.theme import Colors, draw_glass_panel, draw_text_crisp
from src.vision.personalization import STEPS, Recorder, fit, load_progress, save_progress


class TrainingState(BaseState):
    def on_enter(self, **kwargs) -> None:
        self.rows = load_progress(config.FINGER_PROGRESS_PATH)
        self.paused = True
        self.report = None
        self.error = ""
        self.cursor = None
        self.last_action = time.monotonic()
        self._next()
        print(f"Trainer ready. {len(self.rows)}/46 completed. Press SPACE to begin.", flush=True)

    def _next(self) -> None:
        self.wait = 0.45
        self.cursor = None
        self.recorder = Recorder(STEPS[len(self.rows)]) if len(self.rows) < len(STEPS) else None

    def _leave(self) -> None:
        if self.app.training_only:
            self.app.request_quit()
        else:
            self.app.change_state("menu")

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        self.last_action = time.monotonic()
        if event.key in (pygame.K_ESCAPE, pygame.K_q) or self.report:
            self._leave()
        elif event.key == pygame.K_SPACE:
            self.paused = not self.paused
            print("Paused" if self.paused else "Capturing", flush=True)
            self.error = ""
            self._next()
        elif event.key in (pygame.K_r, pygame.K_n):
            if event.key == pygame.K_n and not self.paused:
                return
            self.rows = [] if event.key == pygame.K_n else self.rows[:-1]
            self.error = ""
            self._save()
            self._next()

    def _save(self) -> None:
        try:
            save_progress(self.rows, config.FINGER_PROGRESS_PATH)
        except OSError as exc:
            self.error = "Could not save progress. Check the data folder."
            self.paused = True
            print(exc, flush=True)

    def _finish(self) -> None:
        try:
            profile, report = fit(self.rows)
            profile.save(config.FINGER_PROFILE_PATH, report)
        except (OSError, ValueError) as exc:
            self.error = str(exc)
            self.paused = True
            print("Profile unchanged.", exc, flush=True)
            return
        self.app.apply_profile(profile)
        self.report = report
        self.last_action = time.monotonic()
        print("PROFILE SAVED", json.dumps(report), flush=True)
        # A future session starts fresh. Keep only the fitted profile and metrics.
        try:
            save_progress([], config.FINGER_PROGRESS_PATH)
        except OSError as exc:
            print("Could not clear completed checkpoint", exc, flush=True)

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        idle = time.monotonic() - self.last_action
        if self.report:
            if idle > 8:
                self._leave()
            return
        if idle > 240:
            print("Training idle. Saved progress is available next time.", flush=True)
            self._leave()
            return
        if self.paused:
            return
        if self.recorder is None:
            self._finish()
            return
        self.wait = max(0, self.wait - dt)
        for timestamp, pos, pose in self.app.training_samples:
            self.cursor = pos
            if self.wait:
                continue
            trial = self.recorder.add(timestamp, pos, pose)
            if trial:
                self.rows.append(trial)
                self.last_action = time.monotonic()
                self._save()
                print(f"Accepted {len(self.rows)}/46 {self.recorder.prompt.kind}, "
                      f"{trial.frames} readings, {trial.misses} misses", flush=True)
                self._next()
                if self.recorder is None and not self.paused:
                    self._finish()
                break

    def render(self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float) -> None:
        sc, fonts = self.app.scaler, self.app.fonts
        cyan, gold, white = Colors.BLADE_P1_GLOW, Colors.ACCENT_GOLD, Colors.TEXT_PRIMARY

        def label(text, y, font=fonts.quiz_choice_sp, color=white, x=640):
            draw_text_crisp(screen, font, text, color, sc.pt((x, y)), "center", shadow_offset=sc.px(2))

        def panel(rect):
            draw_glass_panel(screen, pygame.Rect(rect), fill=(8, 18, 36, 238),
                             border=(*cyan, 110), scaler=sc)

        if self.report:
            panel((245, 171, 790, 370))
            label("Profile saved", 243, fonts.screen_header, cyan)
            label(f"46 gestures   /   {self.report['frames']} camera readings", 316)
            label(f"Pose check   {self.report['pose_leave_one_out_correct']} of 46", 366)
            label("Your game will use this profile automatically.", 420, fonts.quiz_choice_1v1)
            label("Press Enter to finish", 480, fonts.caption, gold)
            return

        if self.paused:
            panel((148, 112, 984, 486))
            label("Finger training", 180, fonts.screen_header, white)
            label(f"{len(self.rows)} / 46 saved    •    One hand    •    Keep your wrist visible", 241,
                  fonts.quiz_choice_sp, cyan)
            label("Hold your index on the ring. Then practise closing your fist.", 302)
            label("Touch START with the white dot, then swipe to gold on GO.", 342)
            label("Only measurements stay on this PC. No photos or video are saved.", 393,
                  fonts.quiz_choice_1v1, Colors.TEXT_BRIGHT_SECONDARY)
            label("SPACE   /   Resume" if self.rows else "SPACE   /   Start", 464, fonts.btn_primary, gold)
            label("N   Start over         Esc   Leave with progress saved", 512, fonts.caption)
            if self.error or self.app.tracker_error:
                label(self.error or "Tracker error. Check hand_landmarker.task.", 557, fonts.caption, gold)
            return
        if self.recorder is None:
            return
        p = self.recorder.prompt
        kind = {"hold": "Aim and hold", "fist": "Open hand, then fist", "swipe": "Swipe"}[p.kind]
        if p.kind == "swipe":
            kind = ("Smooth", "Quick", "Fast")[(len(self.rows) - 16) // 10] + " swipe"
        panel((260, 12, 760, 65))
        label(f"{len(self.rows)+1:02} / 46     {kind}", 39, fonts.quiz_choice_sp)
        pygame.draw.rect(screen, (48, 63, 84), sc.rect(pygame.Rect(300, 62, 680, 5)))
        if self.rows:
            width = round(680 * len(self.rows) / len(STEPS))
            pygame.draw.rect(screen, cyan, sc.rect(pygame.Rect(300, 62, width, 5)))

        if p.end:
            a, b = pygame.Vector2(p.start), pygame.Vector2(p.end)
            direction = (b-a).normalize()
            head = b - 81 * direction
            pygame.draw.line(screen, gold, sc.pt(a + 75 * direction), sc.pt(head), sc.px(3))
            for angle in (-30, 30):
                pygame.draw.line(screen, gold, sc.pt(head), sc.pt(head-direction.rotate(angle)*18), sc.px(4))
            pygame.draw.circle(screen, gold, sc.pt(p.end), sc.px(75), sc.px(7 if self.recorder.armed else 3))
            label("END", p.end[1], fonts.btn_compact, gold, p.end[0])
        center = p.start or (640, 340)
        radius = 53 if p.kind == "hold" else 65
        pygame.draw.circle(screen, cyan, sc.pt(center), sc.px(radius), sc.px(4))
        if self.recorder.progress:
            r = radius + 7
            arc = pygame.Rect(center[0]-r, center[1]-r, 2*r, 2*r)
            pygame.draw.arc(screen, white, sc.rect(arc), math.pi/2,
                            math.pi/2 + math.tau*self.recorder.progress, sc.px(6))
        label("START" if p.end else "HOLD" if p.start else "FIST", center[1], fonts.btn_compact, cyan, center[0])
        if self.cursor:
            pygame.draw.circle(screen, (10, 20, 40), sc.pt(self.cursor), sc.px(14))
            pygame.draw.circle(screen, white, sc.pt(self.cursor), sc.px(10))
            pygame.draw.circle(screen, cyan, sc.pt(self.cursor), sc.px(5))
        panel((185, 602, 910, 103))
        cue = self.recorder.message
        if self.wait:
            cue = "Get ready" if not self.rows else "Saved! Get ready"
        if self.app.tracker_error or self.app.camera_status.value == "disconnected":
            cue = "Camera unavailable. Close other webcam apps."
        label(cue, 636, fonts.quiz_prompt_sp, gold if self.recorder.armed else cyan)
        label("Space   Pause     /     R   Redo previous     /     Esc   Save and exit", 679, fonts.caption)
