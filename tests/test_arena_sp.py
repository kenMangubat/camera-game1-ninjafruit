"""Unit tests for PlayerArena scoring, floating popups, 3-lives missed fruit, and GameOverState."""
from __future__ import annotations

import random

import pygame
import pytest

from src import config
from src.app import GameApp
from src.core.arena import PlayerArena
from src.core.entities import Bomb, Fruit


VIEWPORT = pygame.Rect(0, 0, 1280, 720)


def test_arena_per_fruit_score_popups_and_combo_bonus():
    arena = PlayerArena(VIEWPORT, rng=random.Random(11))
    arena.spawner.until_wave = 99.0
    arena.targets = [
        Fruit((250, 360), (0, 0), kind="melon"),
        Fruit((420, 360), (0, 0), kind="mango"),
        Fruit((590, 360), (0, 0), kind="kiwi"),
    ]

    # Single swipe cuts all 3 fruits -> 3 * 10 base + 10 (3x combo bonus) = 40 pts
    arena.update(1 / 60, [((100, 360), (750, 360), 8000.0)])
    assert arena.fruits_sliced == 3
    assert arena.score == 40
    assert arena.max_combo == 3
    popup_texts = [p.text for p in arena.popups]
    assert popup_texts.count("+10") == 3
    assert any("3x COMBO! +10" in t for t in popup_texts)


def test_arena_three_lives_deduct_on_missed_fruit_not_bombs():
    arena = PlayerArena(VIEWPORT, rng=random.Random(4), max_lives=3)
    arena.spawner.until_wave = 99.0

    # Rising fruit below screen (vy < 0) must NOT cost a life
    rising = Fruit((400, 790), (0, -900), kind="tangelo")
    falling_bomb = Bomb((600, 780), (0, 450))
    falling_fruit_1 = Fruit((300, 770), (0, 400), kind="berry")

    arena.targets = [rising, falling_bomb, falling_fruit_1]
    arena.update(1 / 60, [])
    assert arena.lives == 2
    assert arena.fruits_missed == 1
    assert len(arena.missed_markers) == 1
    assert rising in arena.targets

    # Miss 2 more falling fruits -> lives drop 2 -> 1 -> 0 -> eliminated after 0.55s beat
    arena.targets = [
        Fruit((500, 780), (0, 400), kind="kiwi"),
        Fruit((700, 780), (0, 400), kind="melon"),
    ]
    arena.update(1 / 60, [])
    assert arena.lives == 0
    assert arena.sub_state == "dying"
    for _ in range(40):
        arena.update(1 / 60, None)
    assert arena.is_eliminated is True
    assert "3 Fruits Missed" in arena.defeat_reason


def test_play_sp_transitions_to_game_over_and_play_again(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")

    app = GameApp(start_vision=False, start_audio=False)
    try:
        app.start()
        app.change_state("play_sp")
        sp = app.states["play_sp"]
        sp.calibration_gate.skip()
        assert sp.arena is not None
        sp.arena.spawner.until_wave = 99.0

        # Score 10 pts then drop 3 fruits
        sp.arena.targets = [Fruit((400, 360), (0, 0), kind="melon")]
        now = 1.0
        app._landmarks_slot.put(
            type(
                "Snap",
                (),
                {
                    "fingertips_norm": ((200 / 1280, 0.5),),
                    "det_seq": 1,
                    "frame_seq": 1,
                    "timestamp_ns": int(now * 1e9),
                    "frame_width": 640,
                    "frame_height": 480,
                },
            )()
        )
        app.step(1 / 60, now)
        now += 1 / 30
        app._landmarks_slot.put(
            type(
                "Snap",
                (),
                {
                    "fingertips_norm": ((600 / 1280, 0.5),),
                    "det_seq": 2,
                    "frame_seq": 2,
                    "timestamp_ns": int(now * 1e9),
                    "frame_width": 640,
                    "frame_height": 480,
                },
            )()
        )
        app.step(1 / 60, now)
        assert sp.arena.score == 10

        sp.arena.targets = [
            Fruit((300 + i * 120, 780), (0, 500), kind="kiwi") for i in range(3)
        ]
        for _ in range(45):
            now += 1 / 60
            app.step(1 / 60, now)
            if app.active_state_name == "game_over":
                break

        assert app.active_state_name == "game_over"
        assert app.high_score == 10
        go = app.states["game_over"]
        assert go.final_score == 10
        assert go.is_new_best is True

        # Dwell 1.0s on PLAY AGAIN -> fresh 3-life run
        play_again_btn = go.buttons[0]
        for idx in range(110):
            now += 1 / 60
            app._landmarks_slot.put(
                type(
                    "Snap",
                    (),
                    {
                        "fingertips_norm": (
                            (
                                play_again_btn.rect.centerx / 1280,
                                (play_again_btn.rect.centery + 120) / 960,
                            ),
                        ),
                        "det_seq": 10 + idx,
                        "frame_seq": 10 + idx,
                        "timestamp_ns": int(now * 1e9),
                        "frame_width": 640,
                        "frame_height": 480,
                    },
                )()
            )
            app.step(1 / 60, now)
            if app.active_state_name == "play_sp":
                break
        assert app.active_state_name == "play_sp"
        assert app.states["play_sp"].arena.lives == 3
        assert app.states["play_sp"].arena.score == 0
    finally:
        app.shutdown()
