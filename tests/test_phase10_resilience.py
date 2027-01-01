"""Phase 10 resilience & performance checks: backdrop caching, particle cap, camera-missing & F3 overlay."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pygame
import pytest

from src import config
from src.app import GameApp
from src.core.arena import PlayerArena
from src.core.entities import Fruit
from src.vision.camera_thread import CameraStatus, FrameSnapshot


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    instance = GameApp(start_vision=False, start_audio=False, start_fullscreen=False)
    try:
        instance.start()
        yield instance
    finally:
        instance.shutdown()


def test_ar_backdrop_converts_only_on_new_frame_sequence(app, monkeypatch):
    conversions = 0
    original = app._refresh_ar_backdrop

    def counted(rgb):
        nonlocal conversions
        conversions += 1
        return original(rgb)

    monkeypatch.setattr(app, "_refresh_ar_backdrop", counted)

    rgb = np.zeros((480, 640, 3), dtype=np.uint8)
    app._frame_slot.put(FrameSnapshot(rgb, seq_id=1, timestamp_ns=1_000_000, width=640, height=480))
    app.step(1 / 60, 0.016)
    app.step(1 / 60, 0.032)
    app.step(1 / 60, 0.048)
    assert conversions == 1

    app._frame_slot.put(FrameSnapshot(rgb, seq_id=2, timestamp_ns=34_000_000, width=640, height=480))
    app.step(1 / 60, 0.064)
    assert conversions == 2


def test_particle_cap_enforced_under_massive_combo():
    pygame.display.init()
    arena = PlayerArena(pygame.Rect(0, 0, config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
    arena.spawner.until_wave = 999.0
    arena.targets = [
        Fruit((200 + i * 50, 360), (0, 0), kind="melon", gravity=0)
        for i in range(18)
    ]
    arena.update(1 / 60, [((100, 360), (1200, 360), 4000.0)])
    assert arena.fruits_sliced == 18
    assert len(arena.particles) <= config.MAX_PARTICLES_PER_ARENA


def test_camera_disconnected_fallback_and_debug_overlay_do_not_crash(app):
    app._camera_thread = SimpleNamespace(
        status=CameraStatus.DISCONNECTED,
        fps=0.0,
        join=lambda timeout=None: None,
    )
    app.show_debug_fps = True
    for state_name in ("menu", "play_sp", "play_1v1"):
        app.change_state(state_name)
        app.step(1 / 60, 1.0)
        app.step(1 / 60, 1.016)
    assert app.running


def test_frozen_exe_path_resolution(tmp_path):
    exe_dir = tmp_path / "OrchardBlade"
    internal = exe_dir / "_internal"
    (internal / "assets").mkdir(parents=True)
    exe_path = exe_dir / "OrchardBlade.exe"

    root_dir, assets_dir, data_dir = config.resolve_app_dirs(
        frozen=True, executable=exe_path, meipass=internal
    )
    assert root_dir == exe_dir.resolve()
    assert assets_dir == (internal / "assets").resolve()
    assert data_dir == (exe_dir / "data").resolve()

    # If a user adds custom assets next to the exe, prefer local assets.
    (exe_dir / "assets").mkdir()
    _, custom_assets_dir, _ = config.resolve_app_dirs(
        frozen=True, executable=exe_path, meipass=internal
    )
    assert custom_assets_dir == (exe_dir / "assets").resolve()


def test_custom_3d_app_icon_assets_exist_and_load(app):
    assert config.APP_ICON_PNG_PATH.exists()
    assert config.APP_ICON_ICO_PATH.exists()
    assert app._icon_surface is not None
    assert app._icon_surface.get_size() == (256, 256)


