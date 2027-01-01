"""Guided, resumable local webcam training with the production camera pipeline."""
from __future__ import annotations

from dataclasses import replace
import math
import time
from uuid import uuid4

import pygame

from src import config
from src.states.base_state import BaseState
from src.ui.theme import Colors, draw_glass_panel, draw_text_crisp
from src.ui.training_dashboard import PAGE_SIZE, draw_dashboard
from src.vision.distance import FAR_RATIO
from src.vision.index_pose import AIMS, matches_aim
from src.vision.personalization import STEPS, Recorder, checkpoint, normal_size, save_progress, session_prompts
from src.vision.training_store import TrainingStore


class TrainingState(BaseState):
    def on_enter(self, **kwargs) -> None:
        self.session_id, self.rows, self.retries = checkpoint(config.FINGER_PROGRESS_PATH)
        self.steps = session_prompts(self.session_id)
        self.paused = True
        self.report = None
        self.page = None
        self.confirm_restore = False
        self.error = ""
        self.last_action = time.monotonic()
        try:
            self.store = TrainingStore.load(config.FINGER_PROFILE_PATH)
            if any(h["id"] == self.session_id for h in self.store.history):
                self._new_session()
        except (ValueError, OSError) as exc:
            print(exc, flush=True)
            self.error = "Cannot open training history. Check the profile file and reopen training."
            self.store = None
        self._next()

    def _new_session(self) -> None:
        self.rows = []
        self.session_id = uuid4().hex
        self.steps = session_prompts(self.session_id)
        self.retries = 0
        self._save()

    def _next(self) -> None:
        self.wait = 0.45
        self.cursor = None
        self.span = None
        self.axis = None
        self.reference = normal_size(self.rows[:10])
        index = len(self.rows)
        # Checkpoints captured before the distance feature lack a reference.
        if index == len(self.steps) or (index >= len(STEPS) and not self.reference):
            self.recorder = None
        else:
            self.recorder = Recorder(self.steps[index], self.reference)

    def _leave(self) -> None:
        if self.app.training_only:
            self.app.request_quit()
        else:
            self.app.change_state("menu")

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type != pygame.KEYDOWN:
            return
        self.last_action = time.monotonic()
        key = event.key
        if key == pygame.K_q:
            self._leave()
        elif self.confirm_restore:
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                try:
                    self.store.restore()
                    self.app.apply_profile(self.store.profile)
                    self.report = None
                    self.error = "Previous settings restored. All saved sessions are still available."
                except (ValueError, OSError) as exc:
                    print(exc, flush=True)
                    self.error = "Could not restore settings. Check the data folder."
            self.confirm_restore = False
        elif self.page is not None:
            if key in (pygame.K_h, pygame.K_ESCAPE, pygame.K_RETURN):
                self.page = None
            elif key == pygame.K_LEFT:
                self.page = max(0, self.page - 1)
            elif key == pygame.K_RIGHT and (self.page + 1) * PAGE_SIZE < len(self.store.history):
                self.page += 1
        elif key == pygame.K_ESCAPE:
            self._leave()
        elif self.store is None:
            return
        elif self.paused and key == pygame.K_h:
            self.page = 0
        elif self.paused and key == pygame.K_b and self.store.active:
            self.confirm_restore = True
        elif self.report:
            if key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.report = None
        elif key == pygame.K_s and len(self.rows) >= len(STEPS) and self.recorder is not None:
            self._finish(skip_distance=True)
        elif key == pygame.K_a and not self.paused and self.recorder and self.recorder.prompt.aim:
            # Accessible fallback for a hard-to-reach pose. No angle label is recorded.
            self.recorder = Recorder(replace(self.recorder.prompt, aim=None), self.reference)
        elif key == pygame.K_SPACE:
            self.paused = not self.paused
            self.error = ""
            self._next()
        elif key in (pygame.K_r, pygame.K_n):
            if key == pygame.K_n and not self.paused:
                return
            self.error = ""
            if key == pygame.K_n:
                self._new_session()
            elif self.rows:
                self.rows.pop()
                self.retries += 1
                self._save()
            self._next()

    def _save(self) -> bool:
        try:
            save_progress(self.rows, config.FINGER_PROGRESS_PATH, self.session_id, self.retries)
            return True
        except OSError as exc:
            self.error = "Could not save progress. Check the data folder."
            self.paused = True
            print(exc, flush=True)
            return False

    def _finish(self, skip_distance: bool = False) -> None:
        self.paused = True
        # Persist an ID even for old, already-complete checkpoints.
        if not self._save():
            return
        try:
            completed = self.rows[:len(STEPS)] if skip_distance else self.rows
            self.report = self.store.complete(self.session_id, completed, self.retries)
        except (OSError, ValueError) as exc:
            self.error = str(exc) if isinstance(exc, ValueError) else "Save failed. Check the data folder and retry."
            print("Profile unchanged.", exc, flush=True)
            return
        if self.report["accepted"]:
            self.app.apply_profile(self.store.profile)
        self.last_action = time.monotonic()
        self._new_session()
        self._next()

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        idle = time.monotonic() - self.last_action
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
        for timestamp, pos, pose, palm, axis in self.app.training_samples:
            self.cursor = pos
            self.span = palm
            self.axis = axis
            if self.wait:
                continue
            trial = self.recorder.add(timestamp, pos, pose, palm, axis)
            if self.recorder.rejection:
                self.retries += 1
                self._save()
                self.last_action = time.monotonic()
                self.wait = 1.35
                break
            if trial:
                self.rows.append(trial)
                self.last_action = time.monotonic()
                self._save()
                print(f"Accepted {len(self.rows)}/{len(self.steps)} {self.recorder.prompt.kind}, "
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

        if self.paused:
            draw_dashboard(screen, sc, fonts, self.store, len(self.rows), self.retries,
                           self.report, self.page, self.confirm_restore,
                           self.error or ("Tracker unavailable. Check hand_landmarker.task." if self.app.tracker_error else ""))
            return
        if self.recorder is None:
            return
        p = self.recorder.prompt
        kind = {"hold": "Aim and hold", "fist": "Open hand, then fist", "swipe": "Swipe"}[p.kind]
        if p.far:
            kind = "Far hold   /   Keep your palm facing the camera"
        elif p.aim:
            kind = "Point toward the camera" if p.aim == "toward camera" else f"Point {p.aim}"
        elif p.bend:
            kind = "Trace the S-curve" if p.waves == 2 else "Trace the arc"
        elif p.kind == "swipe":
            kind = ("Smooth", "Quick", "Fast")[(len(self.rows) - 16) // 10] + " swipe"
        elif p.kind == "hold":
            kind = "Hold at your usual distance" if not self.rows else "Hold at any angle"
        panel((260, 12, 760, 65))
        label(f"{len(self.rows)+1:02} / {len(self.steps)}     {kind}", 39, fonts.quiz_choice_sp)
        pygame.draw.rect(screen, (48, 63, 84), sc.rect(pygame.Rect(300, 62, 680, 5)))
        if self.rows:
            width = round(680 * len(self.rows) / len(self.steps))
            pygame.draw.rect(screen, cyan, sc.rect(pygame.Rect(300, 62, width, 5)))

        if p.far:
            panel((342, 88, 596, 66))
            ratio = self.span / self.reference if self.span else None
            ready = ratio is not None and ratio <= FAR_RATIO
            value = f"{ratio:.0%}" if ratio else "--"
            label(f"Palm size   {value} of usual     /     Aim for {FAR_RATIO:.0%} or less",
                  110, fonts.quiz_choice_1v1, cyan if ready else gold)
            pygame.draw.rect(screen, (48, 63, 84), sc.rect(pygame.Rect(400, 132, 480, 6)))
            if ratio:
                fill = sc.rect(pygame.Rect(400, 132, round(480 * min(ratio, 1.2) / 1.2), 6))
                pygame.draw.rect(screen, cyan if ready else gold, fill)
            marker = 400 + 480 * FAR_RATIO / 1.2
            pygame.draw.line(screen, white, sc.pt((marker, 128)), sc.pt((marker, 142)), sc.px(2))

        if p.end:
            a, b = pygame.Vector2(p.start), pygame.Vector2(p.end)
            if p.bend:
                path = [pygame.Vector2(p.point(i/100)) for i in range(101)]
                guide = [v for v in path if v.distance_to(a) >= 70 and v.distance_to(b) >= 80]
                points = [sc.pt(v) for v in guide]
                pygame.draw.lines(screen, (12, 24, 40), False, points, sc.px(10))
                pygame.draw.lines(screen, gold, False, points, sc.px(5))
                traced = [sc.pt(v) for v in guide if (v.x-a.x)/(b.x-a.x) <= self.recorder.progress]
                if len(traced) > 1:
                    pygame.draw.lines(screen, cyan, False, traced, sc.px(5))
                for i, gate in enumerate(p.gates()):
                    passed = self.recorder.gates_passed > i
                    pygame.draw.circle(screen, (10, 20, 40), sc.pt(gate), sc.px(30))
                    pygame.draw.circle(screen, cyan if passed else gold, sc.pt(gate), sc.px(30), sc.px(4))
                    label(str(i+1), gate[1], fonts.quiz_choice_sp, cyan if passed else gold, gate[0])
                head = guide[-1]
                direction = (head-guide[-2]).normalize()
            else:
                direction = (b-a).normalize()
                head = b - 81 * direction
                pygame.draw.line(screen, gold, sc.pt(a + 75 * direction), sc.pt(head), sc.px(3))
            for angle in (-30, 30):
                pygame.draw.line(screen, gold, sc.pt(head), sc.pt(head-direction.rotate(angle)*18), sc.px(4))
            pygame.draw.circle(screen, gold, sc.pt(p.end), sc.px(75), sc.px(7 if self.recorder.armed else 3))
            label("END", p.end[1], fonts.btn_compact, gold, p.end[0])
        center = p.start or (640, 340)
        radius = 53 if p.kind == "hold" else 65
        target_color = gold if p.aim and not matches_aim(self.axis, p.aim) else cyan
        pygame.draw.circle(screen, target_color, sc.pt(center), sc.px(radius), sc.px(4))
        if self.recorder.progress:
            r = radius + 7
            arc = pygame.Rect(center[0]-r, center[1]-r, 2*r, 2*r)
            pygame.draw.arc(screen, white, sc.rect(arc), math.pi/2,
                            math.pi/2 + math.tau*self.recorder.progress, sc.px(6))
        if p.aim == "toward camera":
            for ring in (17, 31):
                pygame.draw.circle(screen, target_color, sc.pt(center), sc.px(ring), sc.px(3))
            pygame.draw.circle(screen, target_color, sc.pt(center), sc.px(6))
        elif p.aim:
            direction = pygame.Vector2(AIMS[p.aim][:2])
            c = pygame.Vector2(center)
            head = c + 31 * direction
            pygame.draw.line(screen, target_color, sc.pt(c-28*direction), sc.pt(head), sc.px(6))
            for angle in (-40, 40):
                pygame.draw.line(screen, target_color, sc.pt(head),
                                 sc.pt(head-direction.rotate(angle)*22), sc.px(6))
        else:
            label("START" if p.end else "HOLD" if p.start else "FIST", center[1], fonts.btn_compact, cyan, center[0])
        if self.cursor:
            pygame.draw.circle(screen, (10, 20, 40), sc.pt(self.cursor), sc.px(14))
            pygame.draw.circle(screen, white, sc.pt(self.cursor), sc.px(10))
            pygame.draw.circle(screen, cyan, sc.pt(self.cursor), sc.px(5))
        panel((185, 602, 910, 103))
        cue = self.recorder.message
        if self.wait:
            cue = self.recorder.rejection or ("Get ready" if not self.rows else "Saved! Get ready")
        if p.far and not self.recorder.points and not self.recorder.rejection:
            if not self.span:
                cue = "Keep one hand and your wrist in view"
            elif self.span > self.reference * FAR_RATIO:
                cue = "Step back a little, then point at the circle"
            else:
                cue = "Stay there and point inside the circle"
        if self.app.tracker_error or self.app.camera_status.value == "disconnected":
            cue = "Camera unavailable. Close other webcam apps."
        label(cue, 636, fonts.quiz_prompt_sp, gold if self.recorder.armed else cyan)
        controls = "Space   Pause     /     R   Redo previous     /     Esc   Save and exit"
        if p.far:
            controls += "     /     S   Finish without distance holds"
        elif p.aim:
            controls += "     /     A   Use any angle"
        label(controls, 679, fonts.caption)
