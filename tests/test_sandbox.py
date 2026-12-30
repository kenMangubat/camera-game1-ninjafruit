"""Headless checks for the artwork, trajectories and live swipe pipeline."""
import math
import random

import pygame
import pytest

from src import config
from src.core.entities import Bomb, Fruit, FRUIT_RADII, make_halves
from src.core.sandbox import SlicingSandbox
from src.core.spawner import WaveSpawner
from src.ui.art_baker import bake_sprites, split_fruit_surface
from src.vision import FingerTrackManager


VIEWPORT = pygame.Rect(0, 0, 1280, 720)


@pytest.fixture
def sandbox():
    field = SlicingSandbox(VIEWPORT, random.Random(5))
    field.spawner.until_wave = 10
    return field


def test_art_and_png_override(tmp_path):
    sprites = bake_sprites(tmp_path)
    assert set(sprites) == set(FRUIT_RADII) | {"bomb"}
    for sprite in sprites.values():
        assert sprite.get_at((0, 0)).a == 0
        assert sprite.get_at(sprite.get_rect().center).a == 255
    override = pygame.Surface((32, 16), pygame.SRCALPHA)
    override.fill("#475BCD")
    pygame.image.save(override, tmp_path / "melon.png")
    melon = bake_sprites(tmp_path)["melon"]
    assert melon.get_at(melon.get_rect().center) == pygame.Color("#475BCD")
    assert melon.get_bounding_rect().size == (92, 46)


def test_cut_rim_preserves_transparent_pixels_and_original(sandbox):
    melon = sandbox.sprites["melon"]
    before = pygame.image.tobytes(melon, "RGBA")
    top, bottom = split_fruit_surface(melon, 0)
    for sprite, edge in [(top, top.height - 3), (bottom, 0)]:
        for y in range(edge, edge + 3):
            assert sprite.get_at((0, y)).a == 0
            assert sprite.get_at((sprite.width // 2, y)).g >= 243
    assert pygame.image.tobytes(melon, "RGBA") == before


@pytest.mark.parametrize("angle", [0, math.pi / 2, -math.pi / 4, math.pi])
def test_half_impulses_follow_swipe_normal(sandbox, angle):
    fruit = Fruit((530, 340), (75, -180), angle_deg=52, kind="berry")
    sprites = split_fruit_surface(sandbox.sprites["berry"], angle, rotation_deg=52)
    halves = make_halves(fruit, angle, sprites)
    for sign, half in zip((-1, 1), halves):
        assert half.velocity == pytest.approx(
            (75 - sign * 115 * math.sin(angle), -180 + sign * 115 * math.cos(angle))
        )
        assert half.spin_deg_s == sign * 260
        half.update(0.1)
        assert half.velocity[1] == pytest.approx(-180 + sign * 115 * math.cos(angle) + 98)


def test_launch_and_apex_limits():
    spawner = WaveSpawner(VIEWPORT, random.Random(7), enable_bombs=True)
    # Tier 1 starts gently (1-2 fruits); Tier 5 ramps up to 3-4 fruits
    for elapsed, min_f, max_f in ((0.0, 1, 2), (120.0, 3, 4)):
        spawner.elapsed_s = elapsed
        for _ in range(25):
            wave = spawner.launch_wave()
            assert min_f <= sum(isinstance(t, Fruit) for t in wave) <= max_f
            for body in wave:
                x, y = body.pos
                assert 70 <= x <= 1210 and y == 770
                assert -220 <= body.spin_deg_s <= 220
                apex_time = -body.velocity[1] / body.gravity
                body.update(apex_time)
                assert body.prev_pos == (x, y)
                assert 110 <= body.pos[1] <= 300
                assert body.velocity[1] == pytest.approx(0)
                body.update(apex_time)
                assert body.pos[1] == pytest.approx(y)
                assert 70 <= body.pos[0] <= 1210


def test_wave_spawner_scatters_arcs_and_staggers_launches():
    spawner = WaveSpawner(VIEWPORT, random.Random(19))
    spawner.elapsed_s = 120.0  # Test multi-fruit scatter at Tier 5 (3-4 fruits/wave)
    # Verify individual wave items vary across apex heights and horizontal velocities
    multi_vx_waves = 0
    wide_apex_waves = 0
    for _ in range(20):
        wave = spawner.launch_wave()
        vxs = [b.velocity[0] for b in wave]
        apexes = [b.pos[1] - (b.velocity[1] ** 2) / (2 * b.gravity) for b in wave]
        if max(vxs) - min(vxs) > 120:
            multi_vx_waves += 1
        if max(apexes) - min(apexes) > 70:
            wide_apex_waves += 1
    assert multi_vx_waves >= 18
    assert wide_apex_waves >= 18

    # Verify update(dt) staggers releases instead of dumping all items in 1 frame
    spawner2 = WaveSpawner(VIEWPORT, random.Random(21))
    spawner2.elapsed_s = 120.0
    first_frame = spawner2.update(1 / 60)
    assert len(first_frame) == 1
    total_released = len(first_frame)
    for _ in range(60):  # 1.0 second window
        total_released += len(spawner2.update(1 / 60))
    assert total_released >= 3


def test_fast_tracked_swipe_slices_cluster_once_and_ignores_bomb(sandbox):
    bomb = Bomb((400, 360), (0, 0))
    sandbox.targets = [bomb] + [
        Fruit((x, 360), (0, 0), kind="kiwi") for x in (250, 350, 550, 750)
    ]
    tracker = FingerTrackManager(allow_fast_solo_swipes=True)
    tracker.update_detections([(100, 360)], 0)
    tracker.update_detections([(900, 360)], 1 / 30)
    finger, = tracker.tracks
    swipe = (finger.prev_slice_pos, finger.smooth_pos, finger.speed_px_s)
    sandbox.update(1 / 60, [swipe, swipe])
    assert sandbox.targets == [bomb] and not bomb.sliced
    assert len(sandbox.halves) == 8
    assert 56 <= len(sandbox.particles) <= 80
    assert len(sandbox.flashes) == 4
    for i in range(150):
        sandbox.update(1 / 60, None)
        if i == 8:
            assert not sandbox.flashes
        if i == 33:
            assert not sandbox.particles
    assert not sandbox.targets and not sandbox.halves


def test_no_swipe_after_missing_detection():
    manager = FingerTrackManager(allow_fast_solo_swipes=True)
    manager.update_detections([(160, 350)], 0)
    manager.update_detections([], 0.03)
    manager.update_detections([(560, 350)], 0.06)
    finger, = manager.tracks
    assert finger.prev_slice_pos == finger.smooth_pos
    manager.update_detections([(560, 350)], 0.09)
    assert finger.speed_px_s == 0


def test_target_motion_spans_all_render_ticks_between_detections(sandbox):
    sandbox.targets = [Fruit((300, 340), (0, 1500), kind="berry")]
    for _ in range(3):
        sandbox.update(1 / 60, None)
    sandbox.update(1 / 60, [((100, 365), (900, 365), 12000)])
    assert len(sandbox.halves) == 2


def test_dense_slice_draw_and_particle_limit(sandbox):
    sandbox.targets = [
        Fruit((75 + i * 95, 360), (0, 0), kind="mango") for i in range(12)
    ]
    sandbox.update(1 / 60, [((0, 360), (1280, 360), 14000)])
    assert len(sandbox.halves) == 24
    assert len(sandbox.particles) == config.MAX_PARTICLES_PER_ARENA
    screen = pygame.Surface(VIEWPORT.size)
    layer = pygame.Surface(VIEWPORT.size, pygame.SRCALPHA)
    sandbox.draw(screen, layer, 0.1)
    assert layer.get_bounding_rect().width > 1000
