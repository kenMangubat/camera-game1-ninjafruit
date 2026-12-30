"""Unit tests for procedural WAV generation and AudioManager playback/ducking."""
from __future__ import annotations

import os
import random
import wave

import numpy as np
import pygame
import pytest

from src import config
from src.audio import AudioManager, SOUND_FILENAMES, ensure_sound_assets


def _read_wav_samples(path) -> tuple[int, int, int, np.ndarray]:
    with wave.open(str(path), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        framerate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    data = np.frombuffer(frames, dtype=np.int16).astype(np.float64) / 32767.0
    return channels, sampwidth, framerate, data.reshape(-1, channels)


def test_ensure_sound_assets_generates_valid_stereo_wavs(tmp_path):
    created = ensure_sound_assets(tmp_path)
    assert len(created) == len(SOUND_FILENAMES)
    for filename in SOUND_FILENAMES:
        wav_path = tmp_path / filename
        assert wav_path.exists() and wav_path.stat().st_size > 1000
        channels, sampwidth, framerate, stereo = _read_wav_samples(wav_path)
        assert channels == 2
        assert sampwidth == 2
        assert framerate == config.AUDIO_FREQ
        rms = float(np.sqrt(np.mean(stereo ** 2)))
        peak = float(np.max(np.abs(stereo)))
        assert rms > 0.01, f"{filename} appears silent"
        assert peak <= 1.0

    # BGM loop must be ~24s and continuous across the loop boundary (no click)
    _, _, sr, bgm = _read_wav_samples(tmp_path / "bgm_loop.wav")
    assert bgm.shape[0] / sr == pytest.approx(24.0, abs=0.05)
    seam_jump = float(np.max(np.abs(bgm[-1] - bgm[0])))
    assert seam_jump < 0.05, f"Loop seam discontinuity too high: {seam_jump}"


def test_existing_custom_wav_is_preserved(tmp_path):
    ensure_sound_assets(tmp_path)
    custom = tmp_path / "cut_1.wav"
    sentinel = b"RIFF" + b"\x00" * 100
    custom.write_bytes(sentinel)

    second_run = ensure_sound_assets(tmp_path, force=False)
    assert second_run == []
    assert custom.read_bytes() == sentinel


def test_audio_manager_ducking_mute_and_cut_variety(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    if pygame.mixer.get_init() is not None:
        pygame.mixer.quit()
    AudioManager.pre_init_mixer()
    mgr = AudioManager(sounds_dir=tmp_path, auto_generate=True, rng=random.Random(12))
    try:
        assert mgr.enabled is True
        assert mgr.start_bgm() is True
        assert mgr.bgm_volume == pytest.approx(config.BGM_VOL_NORMAL)

        mgr.set_bgm_ducked(True)
        assert mgr.bgm_ducked is True
        assert mgr.bgm_volume == pytest.approx(config.BGM_VOL_DUCKED)

        mgr.set_bgm_ducked(False)
        assert mgr.bgm_volume == pytest.approx(config.BGM_VOL_NORMAL)

        # Consecutive play_cut calls must never repeat the same variant back-to-back
        seen_indices = []
        for _ in range(12):
            assert mgr.play_cut() is True
            seen_indices.append(mgr._last_cut_idx)
        assert all(a != b for a, b in zip(seen_indices, seen_indices[1:]))
        assert set(seen_indices) == {1, 2, 3}

        assert mgr.play_combo() is True
        assert mgr.play_explosion() is True
        assert mgr.play_hover_tick() is True
        assert mgr.play_button_confirm() is True
        assert mgr.play_quiz_tick() is True
        assert mgr.play_quiz_correct() is True
        assert mgr.play_quiz_wrong() is True

        assert mgr.toggle_mute() is True
        assert mgr.bgm_volume == 0.0
        assert mgr.play_cut() is False
    finally:
        mgr.close()
        pygame.mixer.quit()


def test_audio_manager_graceful_fallback_without_device(tmp_path, monkeypatch):
    ensure_sound_assets(tmp_path)
    if pygame.mixer.get_init() is not None:
        pygame.mixer.quit()

    def _raise_no_audio(*args, **kwargs):
        raise pygame.error("No available audio device")

    monkeypatch.setattr(pygame.mixer, "init", _raise_no_audio)
    mgr = AudioManager(sounds_dir=tmp_path, auto_generate=False)
    assert mgr.enabled is False
    assert mgr.start_bgm() is False
    assert mgr.play_cut() is False
    assert mgr.play_combo() is False
    assert mgr.play_explosion() is False
    mgr.set_bgm_ducked(True)
    mgr.close()


def test_sandbox_reports_cut_and_combo_events():
    from src.core.entities import Fruit
    from src.core.sandbox import SlicingSandbox

    sb = SlicingSandbox(pygame.Rect(0, 0, 1280, 720), random.Random(3))
    sb.spawner.until_wave = 10.0
    sb.targets = [Fruit((x, 360), (0, 0), kind="melon") for x in (250, 400, 550)]

    sb.update(1 / 60, [((100, 360), (700, 360), 9000.0)])
    assert sb.last_sliced_count == 3
    assert sb.last_combo_count == 3

    # Subsequent tick without cuts resets per-tick flags
    sb.update(1 / 60, None)
    assert sb.last_sliced_count == 0
    assert sb.last_combo_count == 0

