"""5-second finger detection & optical tracker calibration gate before gameplay starts."""
from __future__ import annotations

import math
import statistics
from typing import TYPE_CHECKING

import pygame

from src import config
from src.ui.theme import (
    Colors,
    FontBook,
    IDENTITY_SCALER,
    UIScaler,
    draw_glass_panel,
    draw_text_crisp,
    ease_out_back,
)

if TYPE_CHECKING:
    from src.vision.finger_tracks import FingerTrack, FingerTrackManager


class CalibrationGate:
    """Requires 5.0 seconds of active finger detection while calibrating tracker jitter."""

    def __init__(
        self,
        duration_s: float = config.CALIBRATION_DURATION_S,
        flicker_grace_s: float = config.CALIBRATION_FLICKER_GRACE_S,
        go_banner_s: float = config.CALIBRATION_GO_BANNER_S,
    ) -> None:
        self.duration_s = max(1.0, float(duration_s))
        self.flicker_grace_s = max(0.0, float(flicker_grace_s))
        self.go_banner_s = max(0.0, float(go_banner_s))

        self.calibrated_s: float = 0.0
        self.missing_s: float = 0.0
        self.has_finger: bool = False
        self.is_complete: bool = False
        self.just_ticked_second: bool = False
        self.just_completed: bool = False

        self._last_whole_remaining: int = int(math.ceil(self.duration_s))
        self._digit_pop_t: float = 1.0
        self._go_timer: float = 0.0
        self._elapsed_open: float = 0.0
        self._speed_samples: list[float] = []

    def reset(self) -> None:
        self.calibrated_s = 0.0
        self.missing_s = 0.0
        self.has_finger = False
        self.is_complete = False
        self.just_ticked_second = False
        self.just_completed = False
        self._last_whole_remaining = int(math.ceil(self.duration_s))
        self._digit_pop_t = 1.0
        self._go_timer = 0.0
        self._elapsed_open = 0.0
        self._speed_samples.clear()

    def skip(self) -> None:
        """Immediately mark calibration complete (for unit tests targeting post-start physics)."""
        self.calibrated_s = self.duration_s
        self.is_complete = True
        self._go_timer = 0.0

    @property
    def progress(self) -> float:
        return max(0.0, min(1.0, self.calibrated_s / self.duration_s))

    @property
    def remaining_s(self) -> float:
        return max(0.0, self.duration_s - self.calibrated_s)

    @property
    def display_second(self) -> int:
        return max(1, int(math.ceil(self.remaining_s - 1e-6)))

    @property
    def showing_go_banner(self) -> bool:
        return self.is_complete and self._go_timer > 0.0

    def update(
        self,
        dt: float,
        track: FingerTrack | None,
        now_s: float = 0.0,
        track_manager: FingerTrackManager | None = None,
    ) -> bool:
        """Advance calibration. Returns True once gameplay is cleared to run."""
        self.just_ticked_second = False
        self.just_completed = False
        self._elapsed_open += dt
        self._digit_pop_t = min(1.0, self._digit_pop_t + dt / 0.22)

        if self.is_complete:
            if self._go_timer > 0.0:
                self._go_timer = max(0.0, self._go_timer - dt)
            return True

        freshness = track_manager.freshness_s if track_manager is not None else 0.05
        fresh_finger = track is not None and track.observed and (
            now_s <= 0.0 or (now_s - track.last_seen_s) <= freshness
        )
        if fresh_finger and track is not None:
            self.has_finger = True
            self.missing_s = 0.0

            # Sample low-movement speeds to characterize camera/lighting noise floor
            if 0.0 < track.speed_px_s < 220.0 and len(self._speed_samples) < 240:
                self._speed_samples.append(track.speed_px_s)

            self.calibrated_s = min(self.duration_s, self.calibrated_s + dt)
            curr_whole = self.display_second
            if curr_whole < self._last_whole_remaining and self.calibrated_s < self.duration_s:
                self._last_whole_remaining = curr_whole
                self._digit_pop_t = 0.0
                self.just_ticked_second = True

            if self.calibrated_s >= self.duration_s - 1e-6:
                self.calibrated_s = self.duration_s
                self.is_complete = True
                self.just_completed = True
                self._go_timer = self.go_banner_s
                if track_manager is not None and len(self._speed_samples) >= 6:
                    median_noise = float(statistics.median(self._speed_samples))
                    track_manager.apply_calibrated_noise_floor(median_noise)
                return True
        else:
            self.missing_s += dt
            # Brief 0.25s flicker tolerance; beyond that, pause countdown until finger returns
            if self.missing_s > self.flicker_grace_s or self.calibrated_s == 0.0:
                self.has_finger = False

        return False

    def draw(
        self,
        screen: pygame.Surface,
        fonts: FontBook,
        now_s: float,
        *,
        scaler: UIScaler = IDENTITY_SCALER,
        center_x: int = config.SPLIT_X,
        card_width: int = 510,
    ) -> None:
        """Render the studio frosted-glass 5-second calibration HUD card (or brief SLICE! burst)."""
        if self.is_complete:
            if self._go_timer <= 0.0:
                return
            t = 1.0 - (self._go_timer / max(self.go_banner_s, 1e-4))
            alpha = int(255 * (1.0 - t * t))
            txt = fonts.screen_header.render("SLICE!", True, Colors.ACCENT_PLAY)
            txt.set_alpha(alpha)
            screen.blit(txt, txt.get_rect(center=scaler.pt((center_x, 320))))
            return

        enter_t = min(1.0, self._elapsed_open / 0.26)
        lift = int((1.0 - ease_out_back(enter_t)) * 14)

        card_logical = pygame.Rect(0, 0, card_width, 304)
        card_logical.center = (center_x, 340 + lift)
        accent = Colors.ACCENT_PLAY if self.has_finger else Colors.ACCENT_GOLD

        p_card = draw_glass_panel(
            screen,
            card_logical,
            fill=(10, 18, 34, 188),
            border=(*accent, 175),
            border_width=2,
            border_radius=24,
            shadow=True,
            accent_glow=accent,
            tech_corners=True,
            scaler=scaler,
        )

        # 1. Top status pill inside card (use SRCALPHA surface so translucent fill blends cleanly)
        status_text = (
            "CALIBRATING FINGER TRACKER"
            if self.has_finger
            else "WAITING FOR INDEX FINGER"
        )
        pill_txt = fonts.eyebrow.render(status_text, True, accent)
        chip_w = pill_txt.get_width() + scaler.px(38)
        chip_h = pill_txt.get_height() + scaler.px(12)
        chip_rect = pygame.Rect(0, 0, chip_w, chip_h)
        chip_rect.midtop = (p_card.centerx, p_card.y + scaler.px(20))
        chip_surf = pygame.Surface((chip_w, chip_h), pygame.SRCALPHA)
        pygame.draw.rect(chip_surf, (*accent, 36), chip_surf.get_rect(), border_radius=chip_h // 2)
        pygame.draw.rect(
            chip_surf, (*accent, 145), chip_surf.get_rect(), width=1, border_radius=chip_h // 2
        )
        screen.blit(chip_surf, chip_rect.topleft)
        dot_x = chip_rect.x + scaler.px(15)
        pygame.draw.circle(screen, accent, (dot_x, chip_rect.centery), scaler.px(4, minimum=3))
        screen.blit(
            pill_txt,
            (dot_x + scaler.px(11), chip_rect.centery - pill_txt.get_height() // 2),
        )

        # 2. Central Circular Calibration Dial + 5..1 Countdown Numeral
        dial_cx = p_card.centerx
        dial_cy = p_card.y + scaler.px(146)
        dial_r = scaler.px(56)
        track_stroke = scaler.px(5, minimum=3)

        # Background dial track
        pygame.draw.circle(screen, (38, 54, 82), (dial_cx, dial_cy), dial_r, track_stroke)

        # Subtle rotating scanner ticks when waiting for finger
        tick_count = 24
        for i in range(tick_count):
            ang = (2.0 * math.pi * i / tick_count) + (now_s * 0.4 if not self.has_finger else 0.0)
            r_in = dial_r + scaler.px(7)
            r_out = dial_r + scaler.px(11 if i % 6 == 0 else 9)
            c_tick = accent if (i / tick_count) <= self.progress else (71, 85, 105)
            p1 = (dial_cx + r_in * math.cos(ang - math.pi * 0.5), dial_cy + r_in * math.sin(ang - math.pi * 0.5))
            p2 = (dial_cx + r_out * math.cos(ang - math.pi * 0.5), dial_cy + r_out * math.sin(ang - math.pi * 0.5))
            pygame.draw.line(screen, c_tick, p1, p2, scaler.px(1.5, minimum=1))

        # Clockwise progress arc (0 -> 100% over 5.0 seconds)
        prog = self.progress
        if prog > 0.005:
            steps = max(8, int(round(72 * prog)))
            arc_pts: list[tuple[float, float]] = []
            for i in range(steps + 1):
                angle = -math.pi * 0.5 + (2.0 * math.pi * prog) * (i / steps)
                arc_pts.append(
                    (dial_cx + dial_r * math.cos(angle), dial_cy + dial_r * math.sin(angle))
                )
            pygame.draw.lines(screen, accent, False, arc_pts, track_stroke + scaler.px(1))
            pygame.draw.circle(
                screen,
                Colors.TEXT_PRIMARY,
                (int(round(arc_pts[-1][0])), int(round(arc_pts[-1][1]))),
                scaler.px(4, minimum=2),
            )

        # Crisp big countdown digit (5..1)
        pop_scale = 1.0 + 0.18 * (1.0 - ease_out_back(self._digit_pop_t))
        digit_size = int(round(52 * pop_scale))
        digit_font = fonts.get("heavy", digit_size)
        digit_col = Colors.TEXT_PRIMARY if self.has_finger else Colors.ACCENT_GOLD
        draw_text_crisp(
            screen,
            digit_font,
            str(self.display_second),
            digit_col,
            (dial_cx, dial_cy - scaler.px(2)),
            anchor="center",
            shadow_offset=scaler.px(2, minimum=1),
        )

        # 3. Clear human-readable guidance & live calibration percentage
        if self.has_finger:
            pct = int(round(prog * 100))
            headline = f"Finger Locked  •  {pct}% Calibrated"
            subline = "Keep your index straight and sweep slowly side to side"
            head_col = Colors.TEXT_PRIMARY
        elif self.calibrated_s > 0.0:
            headline = "Finger Lost — Timer Paused"
            subline = "Bring your index finger back into camera view"
            head_col = Colors.ACCENT_GOLD
        else:
            headline = "Show One Index Finger to Start"
            subline = "Game starts automatically after 5s calibration"
            head_col = Colors.TEXT_PRIMARY

        draw_text_crisp(
            screen,
            fonts.quiz_choice_1v1,
            headline,
            head_col,
            (p_card.centerx, p_card.bottom - scaler.px(56)),
            anchor="center",
        )
        draw_text_crisp(
            screen,
            fonts.pill_label,
            subline,
            Colors.TEXT_BRIGHT_SECONDARY,
            (p_card.centerx, p_card.bottom - scaler.px(28)),
            anchor="center",
        )
