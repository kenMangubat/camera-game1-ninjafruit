"""Studio-grade frosted-glass Score, 3-Lives, and 1v1 HUD cards rendered at native HiDPI."""
from __future__ import annotations

import math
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
    from src.core.arena import PlayerArena


def draw_heart_emblem(
    surface: pygame.Surface,
    cx: int,
    cy: int,
    size_px: int,
    *,
    alive: bool,
    stroke_px: int = 2,
) -> None:
    """Render a smooth parametric heart life icon (vibrant crimson when alive, cracked slate when lost)."""
    pts: list[tuple[float, float]] = []
    steps = 36
    scale = size_px / 17.0
    for i in range(steps):
        t = 2.0 * math.pi * (i / steps)
        # Classic parametric heart curve
        hx = 16.0 * (math.sin(t) ** 3)
        hy = -(
            13.0 * math.cos(t)
            - 5.0 * math.cos(2.0 * t)
            - 2.0 * math.cos(3.0 * t)
            - math.cos(4.0 * t)
        )
        pts.append((cx + hx * scale, cy + hy * scale))

    if alive:
        # Soft crimson glow halo behind intact heart
        glow_r = max(4, int(round(size_px * 1.15)))
        glow = pygame.Surface((glow_r * 2 + 4, glow_r * 2 + 4), pygame.SRCALPHA)
        pygame.draw.circle(glow, (244, 63, 94, 52), (glow_r + 2, glow_r + 2), glow_r)
        surface.blit(glow, (cx - glow_r - 2, cy - glow_r - 2))

        pygame.draw.polygon(surface, (244, 63, 94), pts)
        pygame.draw.polygon(surface, (253, 164, 175), pts, max(1, stroke_px))
        # Subtle specular highlight dot on upper-left lobe
        hl_r = max(1, int(round(size_px * 0.16)))
        pygame.draw.circle(
            surface,
            (255, 228, 230),
            (int(round(cx - size_px * 0.34)), int(round(cy - size_px * 0.28))),
            hl_r,
        )
    else:
        pygame.draw.polygon(surface, (24, 33, 50), pts)
        pygame.draw.polygon(surface, (71, 85, 105), pts, max(1, stroke_px))
        # Subtle diagonal cross slash showing lost life
        r = max(3, int(round(size_px * 0.36)))
        pygame.draw.line(surface, (100, 116, 139), (cx - r, cy - r), (cx + r, cy + r), max(1, stroke_px))


def draw_sp_hud(
    screen: pygame.Surface,
    fonts: FontBook,
    arena: PlayerArena,
    high_score: int,
    *,
    scaler: UIScaler = IDENTITY_SCALER,
) -> None:
    """Render Single-Player top-left Score card and top-right 3-Lives card."""
    best = max(high_score, arena.score)

    # 1. Top-Left Frosted Score Card
    score_logical = pygame.Rect(24, 18, 248, 92)
    p_score = draw_glass_panel(
        screen,
        score_logical,
        fill=(10, 17, 32, 182),
        border=(56, 189, 248, 128),
        border_width=1,
        border_radius=20,
        shadow=True,
        scaler=scaler,
    )

    pad_x = scaler.px(18)
    top_y = p_score.y + scaler.px(11)
    lbl = fonts.eyebrow.render("SCORE", True, Colors.TEXT_BRIGHT_SECONDARY)
    screen.blit(lbl, (p_score.x + pad_x, top_y))

    best_txt = fonts.eyebrow.render(f"BEST {best}", True, Colors.ACCENT_GOLD)
    screen.blit(
        best_txt,
        (p_score.right - pad_x - best_txt.get_width(), top_y),
    )

    # Dynamic bounce scale when points are earned
    pop_scale = 1.0 + 0.16 * (1.0 - ease_out_back(arena.score_pop_t))
    score_font = fonts.get("display", int(round(40 * pop_scale)))
    draw_text_crisp(
        screen,
        score_font,
        f"{arena.score:,}",
        Colors.TEXT_PRIMARY,
        (p_score.x + pad_x, p_score.y + scaler.px(30)),
        shadow_offset=scaler.px(2, minimum=1),
    )

    # Fruit cut count + wave tier tag on bottom-right of score card
    cut_meta = fonts.eyebrow.render(
        f"{arena.fruits_sliced} CUT  •  TIER {arena.tier}",
        True,
        Colors.HERO_ACCENT_CYAN,
    )
    screen.blit(
        cut_meta,
        (p_score.right - pad_x - cut_meta.get_width(), p_score.bottom - cut_meta.get_height() - scaler.px(10)),
    )

    # 2. Top-Right Frosted 3-Lives Card (flashes crimson rim briefly when a fruit is missed)
    loss_flash = 1.0 - arena.life_loss_flash_t
    lives_border = (
        (239, 68, 68, 235)
        if loss_flash > 0.05
        else (148, 163, 184, 108)
    )
    lives_logical = pygame.Rect(config.SCREEN_WIDTH - 228, 18, 204, 78)
    p_lives = draw_glass_panel(
        screen,
        lives_logical,
        fill=(10, 17, 32, 182),
        border=lives_border,
        border_width=2 if loss_flash > 0.05 else 1,
        border_radius=20,
        shadow=True,
        accent_glow=Colors.ACCENT_DANGER if loss_flash > 0.05 else None,
        scaler=scaler,
    )

    lives_lbl = fonts.eyebrow.render(
        f"LIVES  ({arena.lives}/{arena.max_lives})",
        True,
        Colors.ACCENT_DANGER if arena.lives == 1 else Colors.TEXT_BRIGHT_SECONDARY,
    )
    screen.blit(
        lives_lbl,
        (p_lives.centerx - lives_lbl.get_width() // 2, p_lives.y + scaler.px(10)),
    )

    # 3 Centered Heart Life Emblems
    heart_y = p_lives.y + scaler.px(50)
    heart_spacing = scaler.px(48)
    heart_size = scaler.px(14, minimum=9)
    stroke = scaler.px(2, minimum=1)
    start_hx = p_lives.centerx - ((arena.max_lives - 1) * heart_spacing) // 2
    for idx in range(arena.max_lives):
        hx = start_hx + idx * heart_spacing
        draw_heart_emblem(
            screen,
            hx,
            heart_y,
            heart_size,
            alive=(idx < arena.lives),
            stroke_px=stroke,
        )


DUEL_COLORS = (Colors.BLADE_P1_GLOW, Colors.BLADE_P2_GLOW)
DUEL_CORES = (Colors.BLADE_P1_CORE, Colors.BLADE_P2_CORE)


def draw_crown(screen: pygame.Surface, sc: UIScaler, x: int, y: float) -> None:
    """Small gold vector crown independent of the installed emoji fonts."""
    points = [(-17, -9), (-8, -1), (0, -14), (8, -1), (17, -9), (13, 8), (-13, 8)]
    pygame.draw.polygon(screen, Colors.ACCENT_GOLD, [sc.pt((x+a, y+b)) for a, b in points])
    pygame.draw.line(screen, (255, 239, 153), sc.pt((x-12, y+5)), sc.pt((x+12, y+5)), sc.px(2))
    pygame.draw.circle(screen, (132, 73, 12), sc.pt((x, y)), sc.px(3))


def draw_duel_hud(screen: pygame.Surface, fonts: FontBook, arenas: tuple[PlayerArena, PlayerArena],
                  remaining: float, now_s: float, sc: UIScaler) -> None:
    """Shared timer and divider, lane scores, lives and live leader."""
    width = sc.px(16)
    divider = pygame.Surface((2*width, sc.view_height), pygame.SRCALPHA)
    for offset in range(width):
        alpha = round(120 * (1 - offset / width) ** 2)
        for x, color in ((width-1-offset, DUEL_COLORS[0]), (width+offset, DUEL_COLORS[1])):
            pygame.draw.line(divider, (*color, alpha), (x, 0), (x, sc.view_height))
    screen.blit(divider, (sc.x(config.SPLIT_X) - width, sc.y(0)))
    pygame.draw.line(screen, (226, 232, 240), sc.pt((640, 0)), sc.pt((640, 720)), sc.px(4))
    for side, arena in enumerate(arenas):
        color = DUEL_COLORS[side]
        x = 20 if not side else 946
        draw_glass_panel(screen, pygame.Rect(x, 16, 314, 74), fill=(9, 17, 33, 212),
                         border=(*color, 175), border_radius=20, scaler=sc)
        draw_text_crisp(screen, fonts.btn_compact, f"PLAYER {side+1}", color,
                        sc.pt((x+68, 38)), "center")
        for i in range(3):
            draw_heart_emblem(screen, sc.x(x+40+28*i), sc.y(66), sc.px(10),
                              alive=i < arena.lives, stroke_px=sc.px(1))
        draw_text_crisp(screen, fonts.hud_score, f"{arena.score:04}", Colors.TEXT_PRIMARY,
                        sc.pt((x+194, 51)), "center")
        if arena.score > arenas[1-side].score:
            draw_crown(screen, sc, x+282, 53 + 3*math.sin(now_s*5))
    clock_color = Colors.TEXT_PRIMARY
    if remaining <= 10:
        clock_color = Colors.ACCENT_DANGER
    elif remaining <= 15:
        clock_color = Colors.ACCENT_GOLD
    draw_glass_panel(screen, pygame.Rect(545, 16, 190, 74), fill=(7, 13, 26, 250),
                     border=(*clock_color, 160), border_radius=28, scaler=sc)
    draw_text_crisp(screen, fonts.eyebrow, "TIME", clock_color, sc.pt((640, 34)), "center")
    minutes, seconds = divmod(max(0, math.ceil(remaining - 1e-8)), 60)
    clock_font = fonts.hud_clock
    if remaining <= 10:
        clock_font = fonts.get("mono", 34 + round(3 * math.sin(math.pi * remaining)**2))
    draw_text_crisp(screen, clock_font, f"{minutes:02}:{seconds:02}", clock_color,
                    sc.pt((640, 63)), "center")
