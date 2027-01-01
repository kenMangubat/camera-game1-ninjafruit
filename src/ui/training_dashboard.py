"""Keyboard-operated personal training dashboard and validation history."""
from __future__ import annotations

import pygame

from src.ui.theme import Colors, FontBook, UIScaler, draw_glass_panel, draw_text_crisp
from src.vision.personalization import ALL_STEPS, STEPS, validation_indices
from src.vision.training_store import TrainingStore

PAGE_SIZE = 7
CYAN = Colors.BLADE_P1_GLOW
GOLD = Colors.ACCENT_GOLD
WHITE = Colors.TEXT_PRIMARY
SOFT = Colors.TEXT_BRIGHT_SECONDARY
LINE = (41, 65, 89)


def _version(number: int) -> str:
    return f"v{number}" if number else "Default"


def _percent(value: float | None) -> str:
    return f"{value:.2%}" if value is not None else "--"


def _pixels(value: float | None) -> str:
    return f"{value:.2f} px" if value is not None else "--"


def _retries(count: int) -> str:
    return "1 retry" if count == 1 else f"{count} retries"


def draw_dashboard(screen: pygame.Surface, sc: UIScaler, fonts: FontBook,
                   store: TrainingStore | None, progress: int, retries: int,
                   report: dict | None, page: int | None, confirm: bool, notice: str) -> None:
    def text(value, x, y, font=fonts.quiz_choice_1v1, color=WHITE, anchor="midleft"):
        draw_text_crisp(screen, font, str(value), color, sc.pt((x, y)), anchor)

    def rule(y, left=168, right=1112):
        pygame.draw.line(screen, LINE, sc.pt((left, y)), sc.pt((right, y)), sc.px(1))

    def block(x, y, w, h, color, radius=10):
        pygame.draw.rect(screen, color, sc.rect(pygame.Rect(x, y, w, h)), border_radius=sc.px(radius))

    draw_glass_panel(screen, pygame.Rect(120, 50, 1040, 620), fill=(8, 18, 36, 247),
                     border=(*CYAN, 100), scaler=sc)
    title = "Training history" if page is not None else "Finger training"
    text(title, 168, 110, fonts.get("heavy", 38))
    if not store:
        text(notice, 640, 325, fonts.quiz_choice_1v1, GOLD, "center")
        text("Esc   Leave training", 640, 410, fonts.caption, SOFT, "center")
        return
    history = store.history
    active = store.versions[store.active-1]["profile"] if store.active else {}
    heading = "ACTIVE PROFILE   /   DISTANCE READY" if active.get("far_threshold") else "ACTIVE PROFILE"
    text(heading, 1112, 95, fonts.eyebrow, SOFT, "midright")
    text(_version(store.active), 1112, 123, fonts.quiz_prompt_sp, CYAN, "midright")
    rule(158)

    if confirm:
        text(f"Restore {_version(store.parent)} settings?", 640, 292, fonts.btn_primary, WHITE, "center")
        text("This changes the active profile and keeps all training sessions.",
             640, 355, fonts.quiz_choice_1v1, SOFT, "center")
        text("Enter   Restore          Esc   Cancel", 640, 455, fonts.quiz_choice_sp, GOLD, "center")
        return

    if page is not None:
        if not history:
            text("Finish a session to see its evaluation here.", 640, 340, fonts.quiz_choice_sp, SOFT, "center")
        else:
            for x, label in ((168, "RUN"), (222, "DATE & TIME"), (378, "POSE ACCURACY"),
                             (530, "STRAIGHT ERROR"), (685, "TURN ERROR"), (840, "HOLD JITTER"), (997, "DECISION")):
                text(label, x, 198, fonts.eyebrow, CYAN)
            end = len(history) - page * PAGE_SIZE
            for index in range(end - 1, max(-1, end - PAGE_SIZE - 1), -1):
                item = history[index]
                y = 243 + (end - index - 1) * 44
                text(f"#{index+1}", 168, y, fonts.btn_compact, SOFT)
                text(item["date"].replace("T", " "), 222, y, fonts.pill_label)
                for x, key, display in ((378, "pose", _percent), (530, "error", _percent),
                                        (685, "curve_error", _percent), (840, "jitter", _pixels)):
                    text(f"{display(item['before'].get(key))} / {display(item['after'].get(key))}",
                         x, y, fonts.pill_label)
                action = "Applied" if item["accepted"] else "Kept"
                text(f"{action}  {_version(item['result'])}", 997, y, fonts.pill_label,
                     CYAN if item["accepted"] else GOLD)
                rule(y+22)
            text("Previous / candidate      •      Lower error and jitter are better      •      --  Insufficient data",
                 168, 555, fonts.caption, SOFT)
        text("H or Esc   Back", 168, 620, fonts.btn_compact, GOLD)
        if len(history) > PAGE_SIZE:
            text(f"Left / Right     Page {page+1} of {(len(history)-1)//PAGE_SIZE+1}",
                 1112, 620, fonts.btn_compact, WHITE, "midright")
        return

    valid = sum(item["trials"] for item in history)
    held_out = sum(len(validation_indices(0)) + (2 if h["trials"] > len(STEPS) else 0) for h in history)
    total = valid + sum(item["retries"] for item in history)
    for i, (label, value) in enumerate((("SESSIONS", len(history)), ("ATTEMPTS", total),
                                        ("VALID GESTURES", valid), ("HELD OUT", held_out))):
        x = 168 + i * 245
        text(label, x, 193, fonts.eyebrow, SOFT)
        text(f"{value:,}", x, 229, fonts.hud_clock, WHITE)
    rule(269)
    latest = report or (history[-1] if history else None)
    text("LATEST EVALUATION", 168, 306, fonts.eyebrow, CYAN)
    if latest:
        text("Previous", 460, 306, fonts.caption, SOFT, "midright")
        text("Candidate", 598, 306, fonts.caption, SOFT, "midright")
        for y, key, name in ((336, "pose", "Balanced pose accuracy"),
                             (362, "swipe", "Pointing during swipes"),
                             (388, "error", "Straight motion error"),
                             (414, "curve_error", "Turn prediction error"),
                             (440, "jitter", "Usual hold jitter"),
                             (466, "far_jitter", "Far hold jitter")):
            display = _pixels if key.endswith("jitter") else _percent
            text(name, 168, y, fonts.btn_compact)
            text(display(latest["before"].get(key)), 460, y, fonts.btn_compact, SOFT, "midright")
            text(display(latest["after"].get(key)), 598, y, fonts.btn_compact, WHITE, "midright")
        action = "Applied" if latest["accepted"] else "Kept"
        text(f"{action} {_version(latest['result'])}   /   {latest['reason']}", 168, 493,
             fonts.btn_compact, CYAN if latest["accepted"] else GOLD)
    else:
        text("Ready for the first session", 168, 355, fonts.quiz_choice_sp)
        text("42 gestures train your profile.", 168, 402, fonts.quiz_choice_1v1, SOFT)
        text("12 separate gestures check the result.", 168, 434, fonts.quiz_choice_1v1, SOFT)
        if store.active:
            text("Your earlier profile is the starting point.", 168, 482, fonts.btn_compact, CYAN)

    block(650, 292, 462, 222, (17, 37, 60))
    if report:
        text("SESSION COMPLETE", 677, 325, fonts.eyebrow, CYAN)
        text("Profile updated" if report["accepted"] else "Profile unchanged", 677, 368, fonts.quiz_prompt_sp)
        text(f"{report['trials']} saved gestures   /   {_retries(report['retries'])}", 677, 412)
        text(f"Pointing directions verified    {report['angles']} / 9", 677, 456, fonts.btn_compact, SOFT)
    else:
        text("GUIDED SESSION", 677, 325, fonts.eyebrow, CYAN)
        text(f"{progress} / {len(ALL_STEPS)}", 1085, 325, fonts.btn_compact, WHITE, "midright")
        block(677, 351, 408, 6, LINE)
        if progress:
            block(677, 351, round(408*progress/len(ALL_STEPS)), 6, CYAN)
        text("Keep your hand and wrist visible.", 677, 384)
        text("10 holds with 9 directions   /   6 fists   /   30 swipes", 677, 416, fonts.btn_compact, SOFT)
        text("Step back for 8 far holds at the end.", 677, 445, fonts.btn_compact, CYAN)
        hint = "S   Finish without far holds" if progress >= len(STEPS) else "N   Restart this session"
        text(f"{_retries(retries)}   /   {hint}", 677, 483, fonts.caption, SOFT)

    text(notice or "Only gesture measurements are saved on this PC. No photos or video.",
         640, 550, fonts.caption, GOLD if notice else SOFT, "center")
    rule(577)
    start = "Retry save" if progress == len(ALL_STEPS) else "Resume" if progress else "Start"
    block(168, 597, 224, 50, GOLD)
    text("Enter   Dashboard" if report else f"Space   {start}", 280, 622, fonts.quiz_choice_1v1,
         (13, 26, 42), "center")
    text("H   History", 454, 622, fonts.btn_compact)
    if store.active:
        text("B   Restore previous", 657, 622, fonts.btn_compact)
    text("Esc   Leave training", 1112, 622, fonts.btn_compact, SOFT, "midright")
