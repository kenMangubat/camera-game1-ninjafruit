"""Main menu: PLAY, 1V1, EXIT. See UI_DESIGN.md 6.1. (Task 5)"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import TYPE_CHECKING

import pygame

from src import config
from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.theme import (
    Colors,
    draw_blade_trail,
    draw_fingertip_reticle,
    draw_glass_panel,
    draw_text_outlined,
    ease_out_back,
)
from src.vision.camera_thread import CameraStatus

if TYPE_CHECKING:
    from src.app import GameApp


@dataclass
class _AmbientFruit:
    kind: str
    base_x: float
    y: float
    vy: float
    sway_amp: float
    sway_freq: float
    phase: float
    angle: float
    spin: float


class MenuState(BaseState):
    """Hands-free Main Menu with 1.0s finger-dwell PLAY, 1V1, and EXIT buttons."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        self.buttons: list[HoverButton] = [
            HoverButton(
                pygame.Rect(430, 275, 420, 84),
                label="PLAY",
                subtitle="SINGLE PLAYER",
                accent_color=Colors.ACCENT_PLAY,
                icon="play",
                action_id="play",
            ),
            HoverButton(
                pygame.Rect(430, 385, 420, 84),
                label="1V1",
                subtitle="SPLIT-SCREEN DUEL",
                accent_color=Colors.ACCENT_1V1,
                icon="duel",
                action_id="1v1",
            ),
            HoverButton(
                pygame.Rect(430, 495, 420, 84),
                label="EXIT",
                accent_color=Colors.ACCENT_DANGER,
                icon="exit",
                action_id="exit",
            ),
        ]
        # 4 decorative background fruits drifting along the outer margins (alpha 90)
        self._ambient: list[_AmbientFruit] = [
            _AmbientFruit("melon", 135.0, 190.0, -18.0, 22.0, 0.7, 0.0, 12.0, 14.0),
            _AmbientFruit("mango", 225.0, 520.0, -14.0, 18.0, 0.9, 2.1, -25.0, -18.0),
            _AmbientFruit("tangelo", 1075.0, 240.0, -16.0, 20.0, 0.8, 1.3, 30.0, -15.0),
            _AmbientFruit("kiwi", 1155.0, 560.0, -20.0, 16.0, 1.0, 3.6, -10.0, 20.0),
        ]
        self._elapsed: float = 0.0

    def on_enter(self, **kwargs) -> None:
        self._elapsed = 0.0
        self.app.audio.set_bgm_ducked(False)
        for btn in self.buttons:
            btn.reset()

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.request_quit()

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        self._elapsed += dt

        # Gently drift decorative fruits vertically with smooth wrap
        for item in self._ambient:
            item.y += item.vy * dt
            item.angle = (item.angle + item.spin * dt) % 360.0
            if item.y < -80.0:
                item.y = config.SCREEN_HEIGHT + 80.0

        primary = self.app.track_manager.get_primary_track()
        finger_pos = primary.smooth_pos if primary is not None else None

        confirming_btn = next((b for b in self.buttons if b.confirming), None)
        for btn in self.buttons:
            # Lock sibling buttons while one button plays its 0.15s confirm flash
            pos_arg = finger_pos if (confirming_btn is None or confirming_btn is btn) else None
            triggered = btn.update(pos_arg, dt)
            if btn.just_entered_hover:
                self.app.audio.play_hover_tick()
            if btn.just_confirmed:
                self.app.audio.play_button_confirm()
            if triggered:
                self._activate(btn.action_id)
                return

    def _activate(self, action_id: str) -> None:
        if action_id == "play":
            self.app.change_state("play_sp")
        elif action_id == "1v1":
            self.app.change_state("play_1v1")
        elif action_id == "exit":
            self.app.request_quit()

    def _draw_camera_pill(self, screen: pygame.Surface, now_s: float) -> None:
        rect = pygame.Rect(28, 24, 326, 38)
        draw_glass_panel(screen, rect, border_radius=19, shadow=False)

        cam_status = self.app.camera_status
        has_hand = bool(self.app.track_manager.tracks)
        if self.app.tracker_error:
            dot_col = Colors.ACCENT_DANGER
            text = "TRACKER ERROR — CHECK MODEL"
        elif cam_status == CameraStatus.DISCONNECTED:
            dot_col = Colors.ACCENT_DANGER
            text = "WEBCAM NOT DETECTED"
        elif cam_status == CameraStatus.INITIALIZING:
            dot_col = Colors.ACCENT_GOLD
            text = "CONNECTING WEBCAM..."
        elif has_hand:
            dot_col = Colors.ACCENT_PLAY
            text = "HAND TRACKING ACTIVE"
        else:
            pulse = 0.5 + 0.5 * math.sin(now_s * 5.0)
            dot_col = (
                int(Colors.ACCENT_GOLD[0] * (0.55 + 0.45 * pulse)),
                int(Colors.ACCENT_GOLD[1] * (0.55 + 0.45 * pulse)),
                int(Colors.ACCENT_GOLD[2] * (0.55 + 0.45 * pulse)),
            )
            text = "RAISE INDEX FINGER TO START"

        pygame.draw.circle(screen, dot_col, (rect.x + 20, rect.centery), 6)
        label = self.app.fonts.badge_label.render(text, True, Colors.TEXT_PRIMARY)
        screen.blit(label, (rect.x + 36, rect.centery - label.get_height() // 2))

    def _draw_ambient_fruits(self, screen: pygame.Surface) -> None:
        for item in self._ambient:
            base_sprite = self.app.sprites.get(item.kind)
            if base_sprite is None:
                continue
            rotated = pygame.transform.rotate(base_sprite, item.angle)
            rotated.set_alpha(90)
            x = item.base_x + math.sin(self._elapsed * item.sway_freq + item.phase) * item.sway_amp
            screen.blit(rotated, rotated.get_rect(center=(int(x), int(item.y))))

    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        # 1. Decorative ambient botanical fruits along outer margins
        self._draw_ambient_fruits(screen)

        # 2. Camera readiness status pill (UI_DESIGN.md §6.1)
        self._draw_camera_pill(screen, now_s)

        # 3. Hero Title block with subtle cyan-emerald glow
        enter_t = min(1.0, self._elapsed / 0.28)
        title_lift = int((1.0 - ease_out_back(enter_t)) * 16)
        title_pos = (config.SPLIT_X, 144 + title_lift)
        glow_surf = self.app.fonts.hero_title.render("ORCHARD BLADE", True, Colors.BLADE_P1_GLOW)
        glow_surf.set_alpha(75)
        screen.blit(glow_surf, glow_surf.get_rect(center=(title_pos[0], title_pos[1] + 3)))
        draw_text_outlined(
            screen,
            self.app.fonts.hero_title,
            "ORCHARD BLADE",
            Colors.TEXT_PRIMARY,
            title_pos,
            anchor="center",
            outline_px=3,
        )
        draw_text_outlined(
            screen,
            self.app.fonts.badge_label,
            "SLICE FRUIT   •   OUTSMART BOMBS",
            Colors.TEXT_SECONDARY,
            (config.SPLIT_X, 206 + title_lift),
            anchor="center",
            outline_px=1,
        )

        # 4. Safe-zone 1.0s finger-dwell menu buttons
        for btn in self.buttons:
            btn.draw(screen, self.app.fonts)

        # 5. Helper instructions at bottom
        draw_text_outlined(
            screen,
            self.app.fonts.caption,
            "Hold your index finger over any button for 1 second",
            Colors.TEXT_PRIMARY,
            (config.SPLIT_X, 635),
            anchor="center",
            outline_px=1,
        )
        mute_label = "Muted (M)" if self.app.audio.muted else "M Mute"
        sub_hint = self.app.fonts.caption.render(
            f"{mute_label}   •   F11 Fullscreen   •   F3 Debug FPS   •   Esc Quit",
            True,
            Colors.TEXT_SECONDARY,
        )
        screen.blit(sub_hint, sub_hint.get_rect(center=(config.SPLIT_X, 668)))

        # 6. Topmost primary finger blade & synchronized dwell reticle
        primary = self.app.track_manager.get_primary_track()
        if primary is not None:
            draw_blade_trail(effects_surf, primary, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE)
            screen.blit(effects_surf, (0, 0))
            dwell_progress, dwell_accent = active_dwell_indicator(self.buttons)
            draw_fingertip_reticle(
                screen,
                primary.smooth_pos,
                Colors.BLADE_P1_GLOW,
                Colors.BLADE_P1_CORE,
                dwell_progress=dwell_progress,
                dwell_accent=dwell_accent,
            )
