"""PlayerArena: bounded simulation with scoring, combos, 3 lives (SP & 1v1), and sub-states."""
from __future__ import annotations

from collections.abc import Sequence
import math
import random

import pygame

from src import config
from src.core.collision import Point, resolve_swipe_hits, swept_segment_circle
from src.core.entities import (
    Bomb,
    FloatingPopup,
    Fruit,
    JUICE_COLORS,
    JuiceParticle,
    MissedMarker,
    SlashFlash,
    SlicedHalf,
    juice_burst,
    make_halves,
)
from src.core.spawner import MatchSpawner, MatchWaveSeed, WaveSpawner
from src.ui.art_baker import bake_sprites, split_fruit_surface
from src.ui.theme import (
    Colors,
    FontBook,
    IDENTITY_SCALER,
    UIScaler,
    draw_text_crisp,
    ease_out_cubic,
)


class PlayerArena:
    """Self-contained slicing playfield used by Single-Player (full screen) and 1v1 (per half)."""

    def __init__(
        self,
        viewport: pygame.Rect,
        *,
        sprites: dict[str, pygame.Surface] | None = None,
        rng: random.Random | None = None,
        max_lives: int = config.SP_START_LIVES,
        enable_bombs: bool = False,
        schedule: MatchWaveSeed | None = None,
    ) -> None:
        self.viewport = pygame.Rect(viewport)
        self.rng = rng or random.Random()
        self.sprites = sprites if sprites is not None else bake_sprites()
        self.spawner = (MatchSpawner(self.viewport, schedule) if schedule is not None
                        else WaveSpawner(self.viewport, self.rng, enable_bombs=enable_bombs))

        self.max_lives: int = max(1, int(max_lives))
        self.lives: int = self.max_lives
        self.score: int = 0
        self.fruits_sliced: int = 0
        self.fruits_missed: int = 0
        self.max_combo: int = 1
        self.bombs_defused: int = 0

        self.bomb_grace_s = 0.0
        self.sub_state: str = "running"
        self.defeat_reason: str = ""
        self._dying_timer: float = 0.0

        self.targets: list[Fruit | Bomb] = []
        self.halves: list[SlicedHalf] = []
        self.particles: list[JuiceParticle] = []
        self.flashes: list[SlashFlash] = []
        self.popups: list[FloatingPopup] = []
        self.missed_markers: list[MissedMarker] = []

        self._start_segment: bool = True
        self._combo_timer: float = 0.0
        self._combo_count: int = 0
        self._last_awarded_combo: int = 2

        # Per-tick telemetry & HUD animation triggers
        self.last_sliced_count: int = 0
        self.last_combo_count: int = 0
        self.last_missed_count: int = 0
        self.score_pop_t: float = 1.0
        self.life_loss_flash_t: float = 1.0

    @property
    def tier(self) -> int:
        return self.spawner.tier

    @property
    def is_eliminated(self) -> bool:
        return self.sub_state == "eliminated"

    def finish_quiz(self, failure_reason: str = "") -> None:
        if self.sub_state != "quiz_paused":
            return
        if failure_reason:
            self.defeat_reason = failure_reason
            self.sub_state = "eliminated"
        else:
            self.bombs_defused += 1
            self.bomb_grace_s = config.POST_QUIZ_BOMB_GRACE_S
            self._start_segment = True
            self.sub_state = "running"

    def update(
        self,
        dt: float,
        swipes: list[tuple[Point, Point, float]] | None,
        trail: Sequence[tuple[Point, Point, float]] = (),
    ) -> None:
        """Advance arena physics, slicing, scoring, and missed-fruit life loss.

        trail is the visible blade. It cuts any fruit it touches. Only a measured
        finger swipe can set off a bomb.
        """
        self.last_sliced_count = 0
        self.last_combo_count = 0
        self.last_missed_count = 0
        if self.sub_state in ("quiz_paused", "eliminated"):
            return
        self.score_pop_t = min(1.0, self.score_pop_t + dt / 0.22)
        self.life_loss_flash_t = min(1.0, self.life_loss_flash_t + dt / 0.45)

        bottom = self.viewport.bottom

        # Step cosmetic halves, droplets, flashes, floating '+10' popups & missed markers
        for half in self.halves:
            half.update(dt)
        self.halves = [h for h in self.halves if not h.fallen(bottom + 100)]

        for drop in self.particles:
            drop.update(dt)
        self.particles = [p for p in self.particles if p.age < p.lifetime]

        for flash in self.flashes:
            flash.age += dt
        self.flashes = [f for f in self.flashes if f.age < f.lifetime]

        for popup in self.popups:
            popup.age += dt
        self.popups = [p for p in self.popups if p.age < p.lifetime]

        for marker in self.missed_markers:
            marker.age += dt
        self.missed_markers = [m for m in self.missed_markers if m.age < m.lifetime]

        # Brief dramatic beat after losing final life so player sees '-1 LIFE' before Game Over
        if self.sub_state == "dying":
            for target in self.targets:
                target.update(dt, start_segment=True)
            self._dying_timer -= dt
            if self._dying_timer <= 0.0:
                self.sub_state = "eliminated"
            return

        # Combo window decay
        if self._combo_timer > 0.0:
            self._combo_timer = max(0.0, self._combo_timer - dt)
            if self._combo_timer == 0.0:
                self._combo_count = 0
                self._last_awarded_combo = 2

        # Spawn new wave items & step active ballistic targets
        self.targets.extend(self.spawner.update(dt, active_target_count=len(self.targets)))
        for target in self.targets:
            target.update(dt, start_segment=self._start_segment)
        self._start_segment = swipes is not None

        # Resolve continuous swept blade hits in chronological order along each swipe
        last_cut_pos: Point | None = None
        # One finger per arena. Multiple readings between renders represent
        # consecutive portions of the same motion, including changes of direction.
        count = len(swipes) if swipes else 0
        for index, (start, end, speed) in enumerate(swipes or ()):
            span = (index / count, (index + 1) / count)
            for hit in resolve_swipe_hits(start, end, speed, self.targets, motion_span=span):
                if isinstance(hit.target, Fruit):
                    self._slice_fruit(hit.target, hit.cut_angle_rad)
                    self.last_sliced_count += 1
                    last_cut_pos = hit.target.pos
                elif isinstance(hit.target, Bomb) and self.bomb_grace_s <= 0:
                    hit.target.sliced = True
                    self.sub_state = "quiz_paused"
                    break
            if self.sub_state == "quiz_paused":
                break
        if self.sub_state == "running":
            for start, end, width in trail:
                visible = self.viewport.clipline(start, end)
                if not visible:
                    continue
                for target in self.targets:
                    if not isinstance(target, Fruit) or target.sliced:
                        continue
                    hit, _, angle, _ = swept_segment_circle(
                        *visible, target.pos, target.pos, target.radius, width)
                    if hit:
                        self._slice_fruit(target, angle)
                        self.last_sliced_count += 1
                        last_cut_pos = target.pos
        self.bomb_grace_s = max(0.0, self.bomb_grace_s - dt)

        # Award combo bonus (+10 per extra fruit once combo >= 3 within 0.22s window)
        if self.last_sliced_count > 0:
            self._combo_count += self.last_sliced_count
            self._combo_timer = config.COMBO_WINDOW_S
            self.max_combo = max(self.max_combo, self._combo_count)

            if self._combo_count >= config.COMBO_MIN_COUNT and self._combo_count > self._last_awarded_combo:
                newly_earned = (self._combo_count - self._last_awarded_combo) * config.FRUIT_BASE_SCORE
                self._last_awarded_combo = self._combo_count
                self.score += newly_earned
                self.score_pop_t = 0.0
                self.last_combo_count = self._combo_count
                if last_cut_pos is not None:
                    cx = max(self.viewport.left + 90, min(self.viewport.right - 90, last_cut_pos[0]))
                    cy = max(self.viewport.top + 90, last_cut_pos[1] - 34)
                    self.popups.append(
                        FloatingPopup(
                            pos=(cx, cy),
                            text=f"{self._combo_count}x COMBO! +{newly_earned}",
                            color=Colors.ACCENT_GOLD,
                            is_combo=True,
                        )
                    )

        if self.sub_state == "quiz_paused":
            self.targets = [target for target in self.targets if not target.sliced]
            return

        # Check fallen targets: unsliced Fruits cost 1 life; falling Bombs do NOT cost a life!
        remaining_targets: list[Fruit | Bomb] = []
        for target in self.targets:
            if target.sliced:
                continue
            if target.fallen(bottom + 54):
                if isinstance(target, Fruit) and self.lives > 0:
                    self.lives = max(0, self.lives - 1)
                    self.fruits_missed += 1
                    self.last_missed_count += 1
                    self.life_loss_flash_t = 0.0
                    mx = max(self.viewport.left + 68, min(self.viewport.right - 68, target.pos[0]))
                    self.missed_markers.append(MissedMarker(pos=(mx, bottom - 68)))
                    if self.lives == 0:
                        self.defeat_reason = f"Out of Lives — {self.max_lives} Fruits Missed"
                        self.sub_state = "dying"
                        self._dying_timer = 0.55
                continue
            remaining_targets.append(target)
        self.targets = remaining_targets

    def _slice_fruit(self, fruit: Fruit, angle: float) -> None:
        fruit.sliced = True
        pts = config.FRUIT_BASE_SCORE
        self.score += pts
        self.fruits_sliced += 1
        self.score_pop_t = 0.0

        pieces = split_fruit_surface(
            self.sprites[fruit.kind],
            angle,
            rotation_deg=fruit.angle_deg,
            pulp="#FFDC45" if fruit.kind == "mango" else "#FFF3C4",
        )
        self.halves.extend(make_halves(fruit, angle, pieces))
        self.particles.extend(juice_burst(fruit, angle, self.rng))
        del self.particles[: -config.MAX_PARTICLES_PER_ARENA]
        self.flashes.append(SlashFlash(fruit.pos, angle))

        c_obj = pygame.Color(JUICE_COLORS[fruit.kind]).lerp("white", 0.32)
        px = max(self.viewport.left + 50, min(self.viewport.right - 50, fruit.pos[0]))
        py = max(self.viewport.top + 60, fruit.pos[1] - 12)
        self.popups.append(
            FloatingPopup(
                pos=(px, py),
                text=f"+{pts}",
                color=(c_obj.r, c_obj.g, c_obj.b),
                is_combo=False,
            )
        )

    def draw(
        self,
        screen: pygame.Surface,
        effects: pygame.Surface,
        fonts: FontBook,
        now_s: float,
        *,
        scaler: UIScaler = IDENTITY_SCALER,
    ) -> None:
        """Render arena entities, floating '+10' score callouts, and '-1 LIFE' markers clipped to viewport."""
        prev_screen_clip = screen.get_clip()
        prev_fx_clip = effects.get_clip()
        phys_clip = scaler.rect(self.viewport)
        screen.set_clip(phys_clip)
        effects.set_clip(phys_clip)

        try:
            for target in self.targets:
                center_px = scaler.pt(target.pos)
                if isinstance(target, Bomb):
                    sprite = self.sprites["bomb"]
                    _draw_fuse(effects, target, now_s, scaler)
                else:
                    sprite = pygame.transform.rotate(self.sprites[target.kind], target.angle_deg)
                screen.blit(sprite, sprite.get_rect(center=center_px))

            for half in self.halves:
                sprite = pygame.transform.rotate(half.sprite, half.angle_deg)
                screen.blit(sprite, sprite.get_rect(center=scaler.pt(half.pos)))

            for drop in self.particles:
                fade = 1.0 - drop.age / drop.lifetime
                radius = scaler.px(drop.radius * math.sqrt(max(0.0, fade)), minimum=1)
                px, py = scaler.pt(drop.pos)
                pygame.draw.circle(effects, (*drop.color[:3], round(255 * fade)), (px, py), radius)
                if radius > scaler.px(3, minimum=2):
                    pygame.draw.circle(
                        effects,
                        (255, 245, 212, round(220 * fade)),
                        (px - scaler.px(1), py - scaler.px(2)),
                        scaler.px(1),
                    )

            for flash in self.flashes:
                fade = 1.0 - flash.age / flash.lifetime
                center = pygame.Vector2(scaler.pt(flash.pos))
                tangent = pygame.Vector2(scaler.px(45), 0).rotate_rad(flash.angle_rad)
                normal = pygame.Vector2(-tangent.y, tangent.x) * (0.09 * fade)
                pygame.draw.polygon(
                    effects,
                    (255, 255, 240, round(255 * fade)),
                    [center - tangent, center + normal, center + tangent, center - normal],
                )

            # Floating per-fruit '+10' & '3x COMBO! +10' score callouts
            for popup in self.popups:
                t = min(1.0, popup.age / popup.lifetime)
                drift_y = -56.0 * ease_out_cubic(t)
                alpha = 255 if t < 0.62 else int(255 * (1.0 - (t - 0.62) / 0.38))
                font = fonts.btn_primary if popup.is_combo else fonts.quiz_prompt_sp
                px, py = scaler.pt((popup.pos[0], popup.pos[1] + drift_y))
                sh = font.render(popup.text, True, (2, 6, 16))
                sh.set_alpha(int(alpha * 0.72))
                fg = font.render(popup.text, True, popup.color)
                fg.set_alpha(alpha)
                r = fg.get_rect(center=(px, py))
                screen.blit(sh, (r.x, r.y + scaler.px(2, minimum=1)))
                screen.blit(fg, r)

            # Bottom-edge '-1 LIFE' warning pill when an unsliced fruit drops off-screen
            for marker in self.missed_markers:
                t = min(1.0, marker.age / marker.lifetime)
                drift_y = -28.0 * ease_out_cubic(t)
                alpha = 255 if t < 0.65 else int(255 * (1.0 - (t - 0.65) / 0.35))
                px, py = scaler.pt((marker.pos[0], marker.pos[1] + drift_y))
                txt = fonts.btn_compact.render("-1 LIFE", True, Colors.TEXT_PRIMARY)
                icon_space = scaler.px(18)
                bw = txt.get_width() + icon_space + scaler.px(26)
                bh = txt.get_height() + scaler.px(12)
                badge = pygame.Surface((bw, bh), pygame.SRCALPHA)
                pygame.draw.rect(
                    badge,
                    (36, 10, 18, int(210 * (alpha / 255.0))),
                    badge.get_rect(),
                    border_radius=bh // 2,
                )
                pygame.draw.rect(
                    badge,
                    (*Colors.ACCENT_DANGER, alpha),
                    badge.get_rect(),
                    width=scaler.px(2, minimum=1),
                    border_radius=bh // 2,
                )
                # Crisp geometric X icon (never missing glyph box)
                xc = scaler.px(17)
                yc = bh // 2
                xr = scaler.px(5, minimum=3)
                xw = scaler.px(2.4, minimum=2)
                pygame.draw.line(badge, (*Colors.ACCENT_DANGER, alpha), (xc - xr, yc - xr), (xc + xr, yc + xr), xw)
                pygame.draw.line(badge, (*Colors.ACCENT_DANGER, alpha), (xc + xr, yc - xr), (xc - xr, yc + xr), xw)
                txt.set_alpha(alpha)
                badge.blit(txt, (xc + xr + scaler.px(8), yc - txt.get_height() // 2))
                screen.blit(badge, (px - bw // 2, py - bh // 2))
        finally:
            screen.set_clip(prev_screen_clip)
            effects.set_clip(prev_fx_clip)


def _draw_fuse(layer: pygame.Surface, bomb: Bomb, now_s: float, scaler: UIScaler) -> None:
    pulse = round(115 + 45 * math.sin(9 * now_s))
    center_px = scaler.pt(bomb.pos)
    pygame.draw.circle(
        layer,
        (239, 68, 68, pulse),
        center_px,
        scaler.px(bomb.radius + 5),
        scaler.px(3, minimum=2),
    )
    tip = pygame.Vector2(center_px) + (scaler.px(25), -scaler.px(49))
    for i in range(7):
        age = (now_s * 5 + i / 7) % 1
        ray = pygame.Vector2(scaler.px(4 + age * 13), 0).rotate(i * 51 + now_s * 90)
        color = "#FDE047" if age < 0.55 else "#EF4444"
        pygame.draw.line(layer, color, tip + ray * 0.65, tip + ray, scaler.px(2, minimum=1))
    pygame.draw.circle(layer, "#FFFFC0", tip, scaler.px(3, minimum=2))
