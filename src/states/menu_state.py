"""Studio-grade HiDPI frosted-glass Main Menu: PLAY, 1V1 DUEL, EXIT."""
from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from src import config
from src.states.base_state import BaseState
from src.ui.hover_button import HoverButton, active_dwell_indicator
from src.ui.theme import (
    Colors,
    build_tech_grid_overlay,
    draw_blade_trail,
    draw_fingertip_reticle,
    draw_glass_panel,
    draw_text_crisp,
    ease_out_back,
)
from src.vision.camera_thread import CameraStatus

if TYPE_CHECKING:
    from src.app import GameApp


class MenuState(BaseState):
    """Hands-free native-resolution frosted-glass Main Menu with vertically aligned cards."""

    def __init__(self, app: GameApp) -> None:
        super().__init__(app)
        # Clean centered vertical stack — all 3 cards aligned with equal width & even spacing
        self.buttons: list[HoverButton] = [
            HoverButton(
                pygame.Rect(410, 266, 460, 88),
                label="PLAY",
                subtitle="Single Player",
                accent_color=Colors.ACCENT_PLAY,
                icon="play",
                action_id="play",
                border_radius=22,
            ),
            HoverButton(
                pygame.Rect(410, 376, 460, 88),
                label="1V1",
                subtitle="Two players  •  60 seconds",
                accent_color=Colors.ACCENT_1V1,
                icon="duel",
                action_id="1v1",
                border_radius=22,
            ),
            HoverButton(
                pygame.Rect(410, 486, 460, 88),
                label="EXIT",
                subtitle="Quit Game",
                accent_color=Colors.ACCENT_DANGER,
                icon="exit",
                action_id="exit",
                border_radius=22,
            ),
        ]
        self._tech_overlay = build_tech_grid_overlay(
            *self.app.screen.get_size(), scaler=self.app.scaler
        )
        self._elapsed: float = 0.0

    def on_display_resize(self) -> None:
        self._tech_overlay = build_tech_grid_overlay(
            *self.app.screen.get_size(), scaler=self.app.scaler
        )

    def on_enter(self, **kwargs) -> None:
        self._elapsed = 0.0
        self.app.audio.set_bgm_ducked(False)
        for btn in self.buttons:
            btn.reset()

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_t:
            self.app.change_state("training")
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.app.request_quit()

    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        self._elapsed += dt

        primary = self.app.track_manager.get_primary_track()
        finger_pos = primary.dwell_pos if primary is not None else None

        confirming_btn = next((b for b in self.buttons if b.confirming), None)
        for btn in self.buttons:
            pos_arg = finger_pos if (confirming_btn is None or confirming_btn is btn) else None
            triggered = btn.update_camera(pos_arg, dt)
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

    def _draw_top_bar(self, screen: pygame.Surface, now_s: float) -> None:
        sc = self.app.scaler
        cam_status = self.app.camera_status
        has_hand = bool(self.app.track_manager.tracks)
        if self.app.tracker_error:
            dot_col = Colors.ACCENT_DANGER
            text = "Tracker Error — Check Model"
        elif cam_status == CameraStatus.DISCONNECTED:
            dot_col = Colors.ACCENT_DANGER
            text = "Webcam Not Detected"
        elif cam_status == CameraStatus.INITIALIZING:
            dot_col = Colors.ACCENT_GOLD
            text = "Connecting Webcam..."
        elif has_hand:
            dot_col = Colors.ACCENT_PLAY
            text = "Hand Tracking Active"
        else:
            dot_col = Colors.ACCENT_GOLD
            text = "Raise Index Finger to Start"

        label_surf = self.app.fonts.pill_label.render(text, True, Colors.TEXT_PRIMARY)
        pill_phys_w = label_surf.get_width() + sc.px(56)
        pill_logical_w = max(235, int(round(pill_phys_w / sc.scale)))
        p_rect = draw_glass_panel(
            screen,
            pygame.Rect(28, 22, pill_logical_w, 40),
            fill=(10, 17, 32, 184),
            border=(*dot_col, 145),
            border_width=1,
            border_radius=20,
            shadow=False,
            scaler=sc,
        )
        cx, cy = p_rect.x + sc.px(21), p_rect.centery
        pulse = (now_s * 1.35) % 1.0
        ring_r = sc.px(5 + pulse * 7)
        ring_a = int(165 * (1.0 - pulse))
        ring_dim = sc.px(32)
        ring_surf = pygame.Surface((ring_dim, ring_dim), pygame.SRCALPHA)
        pygame.draw.circle(
            ring_surf,
            (*dot_col, ring_a),
            (ring_dim // 2, ring_dim // 2),
            ring_r,
            sc.px(2, minimum=1),
        )
        screen.blit(ring_surf, (cx - ring_dim // 2, cy - ring_dim // 2))
        pygame.draw.circle(screen, dot_col, (cx, cy), sc.px(5, minimum=3))
        screen.blit(label_surf, (p_rect.x + sc.px(38), cy - label_surf.get_height() // 2))

    def _draw_hero_header(self, screen: pygame.Surface) -> None:
        sc = self.app.scaler
        enter_t = min(1.0, self._elapsed / 0.30)
        lift = (1.0 - ease_out_back(enter_t)) * 16.0

        # Two-tone razor-sharp Hero Lockup ("ORCHARD " white + "BLADE" electric ice-cyan)
        word1 = "ORCHARD "
        word2 = "BLADE"
        w1_surf = self.app.fonts.hero_title.render(word1, True, Colors.TEXT_PRIMARY)
        w2_surf = self.app.fonts.hero_title.render(word2, True, Colors.HERO_ACCENT_CYAN)
        total_w = w1_surf.get_width() + w2_surf.get_width()
        center_x = sc.x(config.SPLIT_X)
        title_cy = sc.y(142 + lift)
        start_x = center_x - total_w // 2
        top_y = title_cy - w1_surf.get_height() // 2
        sh_off = sc.px(3, minimum=2)

        sh1 = self.app.fonts.hero_title.render(word1, True, (2, 6, 16))
        sh2 = self.app.fonts.hero_title.render(word2, True, (2, 6, 16))
        sh1.set_alpha(165)
        sh2.set_alpha(165)
        screen.blit(sh1, (start_x, top_y + sh_off))
        screen.blit(sh2, (start_x + w1_surf.get_width(), top_y + sh_off))
        screen.blit(w1_surf, (start_x, top_y))
        screen.blit(w2_surf, (start_x + w1_surf.get_width(), top_y))

        # Clean glowing laser accent line + diamond
        div_w = sc.px(360)
        div_h = sc.px(12, minimum=8)
        div_cy = sc.y(192 + lift)
        div_surf = pygame.Surface((div_w, div_h), pygame.SRCALPHA)
        half = div_w // 2 - sc.px(12)
        mid_y = div_h // 2
        for i in range(max(1, half)):
            alpha = int(200 * (i / half))
            pygame.draw.line(div_surf, (*Colors.HERO_ACCENT_CYAN, alpha), (i, mid_y), (i, mid_y))
            pygame.draw.line(
                div_surf,
                (*Colors.BLADE_P2_GLOW, alpha),
                (div_w - 1 - i, mid_y),
                (div_w - 1 - i, mid_y),
            )
        dr = sc.px(4, minimum=3)
        cx_d = div_w // 2
        diamond = [(cx_d, mid_y - dr), (cx_d + dr, mid_y), (cx_d, mid_y + dr), (cx_d - dr, mid_y)]
        pygame.draw.polygon(div_surf, Colors.TEXT_PRIMARY, diamond)
        screen.blit(div_surf, (center_x - div_w // 2, div_cy - mid_y))

        draw_text_crisp(
            screen,
            self.app.fonts.caption,
            "Hold your index finger on a button for 1 second",
            Colors.TEXT_BRIGHT_SECONDARY,
            (center_x, sc.y(220 + lift)),
            anchor="center",
            shadow_offset=sc.px(1, minimum=1),
        )

    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        sc = self.app.scaler
        screen.blit(self._tech_overlay, (0, 0))

        self._draw_top_bar(screen, now_s)
        self._draw_hero_header(screen)
        draw_text_crisp(
            screen, self.app.fonts.caption,
            "Personal profile active   /   T for training dashboard" if self.app.profile else "T   /   Train finger tracking",
            Colors.TEXT_BRIGHT_SECONDARY, sc.pt((640, 638)), anchor="center",
        )

        for btn in self.buttons:
            btn.draw(screen, self.app.fonts, scaler=sc)

        primary = self.app.track_manager.get_primary_track()
        if primary is not None:
            draw_blade_trail(
                effects_surf, primary, Colors.BLADE_P1_GLOW, Colors.BLADE_P1_CORE, scaler=sc
            )
            screen.blit(effects_surf, (0, 0))
            dwell_progress, dwell_accent = active_dwell_indicator(self.buttons)
            draw_fingertip_reticle(
                screen,
                primary.smooth_pos,
                Colors.BLADE_P1_GLOW,
                Colors.BLADE_P1_CORE,
                dwell_progress=dwell_progress,
                dwell_accent=dwell_accent,
                scaler=sc,
            )
