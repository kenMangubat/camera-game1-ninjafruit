"""Unit and headless integration tests for HoverButton, MenuState, and GameApp."""
from __future__ import annotations

import pygame
import pytest

from src import config
from src.app import GameApp
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.theme import Colors, FontBook, wrap_text


def test_hover_button_warmup_dwell_coyote_and_hysteresis():
    btn = HoverButton(pygame.Rect(430, 275, 420, 84), "PLAY", Colors.ACCENT_PLAY)
    center = btn.rect.center

    # During 0.40s warmup, hovering does not accumulate dwell
    for _ in range(8):
        assert btn.update(center, 0.05) is False
    assert btn.progress == 0.0
    assert btn.warmup_remaining == 0.0

    # First tick after warmup enters hover and fires just_entered_hover once
    assert btn.update(center, 0.05) is False
    assert btn.hovered is True
    assert btn.just_entered_hover is True
    assert btn.progress == pytest.approx(0.05)

    # Hover hysteresis (+8 px): 5 px outside rect stays hovered while already hovered
    just_outside = (btn.rect.right + 5, btn.rect.centery)
    assert btn.update(just_outside, 0.45) is False
    assert btn.hovered is True
    assert btn.just_entered_hover is False
    assert btn.progress == pytest.approx(0.50)

    # Brief 0.10s dropout decays smoothly at 2.5/s (0.50 -> 0.25), does NOT snap to 0
    assert btn.update(None, 0.10) is False
    assert btn.hovered is False
    assert btn.progress == pytest.approx(0.25)

    # Resume dwelling for 0.75s -> hits 1.00 and enters 0.15s confirm flash
    assert btn.update(center, 0.75) is False
    assert btn.confirming is True
    assert btn.just_confirmed is True

    # Confirm flash completes after 0.15s and returns True
    assert btn.update(center, 0.10) is False
    assert btn.update(center, 0.06) is True
    assert btn.confirming is False


def test_menu_buttons_in_safe_webcam_zone_and_state_transitions(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")

    app = GameApp(start_vision=False, start_audio=False)
    try:
        app.start()
        assert app.active_state_name == "menu"
        menu = app.states["menu"]
        safe_zone = pygame.Rect(100, 130, 1080, 480)
        for btn in menu.buttons:
            assert safe_zone.contains(btn.rect), f"{btn.label} outside safe zone: {btn.rect}"

        play_btn, duel_btn, exit_btn = menu.buttons

        # 1. Partial 0.5s hover over PLAY then leave -> stays on menu and decays cleanly
        now = 1.0
        for _ in range(55):  # ~0.40s warmup + ~0.50s dwell at 60 FPS
            now += 1 / 60
            app.track_manager.update_detections([play_btn.rect.center], now)
            app.step(1 / 60, now)
        assert app.active_state_name == "menu"
        assert 0.35 < play_btn.progress < 0.70

        for _ in range(30):  # Move finger away -> decays to 0
            now += 1 / 60
            app.track_manager.update_detections([(100.0, 100.0)], now)
            app.step(1 / 60, now)
        assert play_btn.progress == 0.0
        assert app.active_state_name == "menu"

        # 2. Dwell full 1.0s + 0.15s flash on PLAY -> switches to play_sp
        for _ in range(80):
            now += 1 / 60
            app.track_manager.update_detections([play_btn.rect.center], now)
            app.step(1 / 60, now)
            if app.active_state_name == "play_sp":
                break
        assert app.active_state_name == "play_sp"

        # Return to menu via Esc
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        now += 1 / 60
        app.step(1 / 60, now)
        assert app.active_state_name == "menu"

        # 3. Dwell 1.0s on 1V1 -> switches to play_1v1
        for _ in range(110):
            now += 1 / 60
            app.track_manager.update_detections([duel_btn.rect.center], now)
            app.step(1 / 60, now)
            if app.active_state_name == "play_1v1":
                break
        assert app.active_state_name == "play_1v1"

        # Return to menu via 1V1 MAIN MENU dwell button
        back_btn = app.states["play_1v1"].menu_button
        for _ in range(110):
            now += 1 / 60
            app.track_manager.update_detections([back_btn.rect.center], now)
            app.step(1 / 60, now)
            if app.active_state_name == "menu":
                break
        assert app.active_state_name == "menu"

        # 4. Dwell 1.0s on EXIT -> requests clean app quit
        for _ in range(110):
            now += 1 / 60
            app.track_manager.update_detections([exit_btn.rect.center], now)
            app.step(1 / 60, now)
            if not app.running:
                break
        assert app.running is False
    finally:
        app.shutdown()


def test_wrap_text_and_active_dwell_indicator():
    pygame.font.init()
    fonts = FontBook()
    lines = wrap_text(fonts.quiz_prompt_1v1, "Which gas makes up most of Earth's atmosphere?", 280, max_lines=3)
    assert 1 <= len(lines) <= 3
    assert "atmosphere?" in " ".join(lines)

    b1 = HoverButton(pygame.Rect(0, 0, 100, 50), "A", Colors.ACCENT_PLAY)
    b2 = HoverButton(pygame.Rect(0, 60, 100, 50), "B", Colors.ACCENT_DANGER)
    b1.progress = 0.2
    b2.progress = 0.7
    prog, accent = active_dwell_indicator([b1, b2])
    assert prog == pytest.approx(0.7)
    assert accent == Colors.ACCENT_DANGER


def test_fullscreen_default_toggle_and_minimize_pause(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")

    app = GameApp(start_vision=False, start_audio=False)
    try:
        app.start()
        assert app.fullscreen is True
        assert bool(app.screen.get_flags() & pygame.FULLSCREEN)

        # F11 switches to windowed mode
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=0))
        app.step(1 / 60, 1.0)
        assert app.fullscreen is False

        # Alt+Enter switches back to fullscreen
        pygame.event.post(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=pygame.KMOD_ALT)
        )
        app.step(1 / 60, 1.02)
        assert app.fullscreen is True

        # Switch to play_sp (skip 5s calibration to test active gameplay minimize-pause)
        app.change_state("play_sp")
        sp = app.states["play_sp"]
        assert sp.sandbox is not None
        sp.calibration_gate.skip()
        sp.sandbox.spawner.until_wave = 0.5
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F10, mod=0))
        app.step(1 / 60, 1.04)
        assert app.is_minimized is True
        frozen_timer = sp.sandbox.spawner.until_wave

        for i in range(10):
            app.step(1 / 60, 1.06 + i * (1 / 60))
        assert sp.sandbox.spawner.until_wave == frozen_timer

        # Restore window -> simulation resumes cleanly
        pygame.event.post(pygame.event.Event(pygame.WINDOWRESTORED))
        app.step(1 / 60, 1.30)
        assert app.is_minimized is False
        assert sp.sandbox.spawner.until_wave < frozen_timer
    finally:
        app.shutdown()


def test_hidpi_scaler_and_native_font_scaling():
    from src.ui.theme import UIScaler

    pygame.font.init()
    sc = UIScaler.for_surface(1920, 1080)
    assert sc.scale == pytest.approx(1.5)
    assert sc.pt((640, 360)) == (960, 540)
    assert sc.rect(pygame.Rect(340, 278, 600, 114)) == pygame.Rect(510, 417, 900, 171)

    fonts_720 = FontBook(scale=1.0)
    fonts_1080 = FontBook(scale=1.5)
    # 1080p native fonts must render genuinely 1.5x taller glyphs rather than upscaling bitmaps
    h_720 = fonts_720.btn_compact.size("MENU")[1]
    h_1080 = fonts_1080.btn_compact.size("MENU")[1]
    assert h_1080 > h_720 * 1.35


def test_five_second_finger_calibration_gate_blocks_until_finger_detected(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")

    app = GameApp(start_vision=False, start_audio=False)
    try:
        app.start()
        app.change_state("play_sp")
        sp = app.states["play_sp"]
        gate = sp.calibration_gate
        assert gate.is_complete is False
        assert gate.display_second == 5

        # 1. Run 8 full seconds WITHOUT any finger -> game must NOT start!
        now = 1.0
        for _ in range(8 * 60):
            now += 1 / 60
            app.step(1 / 60, now)
        assert gate.is_complete is False
        assert gate.calibrated_s == 0.0
        assert gate.display_second == 5
        assert sp.sandbox.targets == []

        # 2. Show finger for ~2.2 seconds -> calibrates to ~44%, displays 3s left
        for i in range(132):
            now += 1 / 60
            app.track_manager.update_detections([(600.0 + (i % 5) * 0.6, 360.0)], now)
            app.step(1 / 60, now)
        assert gate.is_complete is False
        assert 2.1 < gate.calibrated_s < 2.3
        assert gate.display_second == 3
        saved_progress = gate.calibrated_s

        # 3. Hide finger for 3 seconds -> countdown pauses and still refuses to start
        for _ in range(180):
            now += 1 / 60
            app.track_manager.update_detections([], now)
            app.step(1 / 60, now)
        assert gate.is_complete is False
        assert gate.has_finger is False
        assert gate.calibrated_s == pytest.approx(saved_progress, abs=0.06)
        assert sp.sandbox.targets == []

        # 4. Return finger for remaining ~2.9 seconds -> completes 5s calibration & launches fruit!
        for i in range(180):
            now += 1 / 60
            app.track_manager.update_detections([(620.0 + (i % 4) * 0.8, 350.0)], now)
            app.step(1 / 60, now)
        assert gate.is_complete is True
        assert len(sp.sandbox.targets) >= 1
    finally:
        app.shutdown()



