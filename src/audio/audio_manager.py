"""Mixer channels, pitch-varied cuts, BGM ducking during questions. (Task 4)"""
from __future__ import annotations

from pathlib import Path
import random

import pygame

from src import config
from src.audio.sound_generator import ensure_sound_assets


class AudioManager:
    """Low-latency Pygame mixer wrapper with graceful silent fallback if no audio device exists."""

    _SFX_VOLUMES: dict[str, float] = {
        "cut_1": 0.72,
        "cut_2": 0.72,
        "cut_3": 0.72,
        "combo": 0.78,
        "bomb_explode": 0.88,
        "hover_tick": 0.42,
        "button_confirm": 0.65,
        "quiz_tick": 0.58,
        "quiz_correct": 0.75,
        "quiz_wrong": 0.75,
    }

    def __init__(
        self,
        sounds_dir: Path = config.SOUNDS_DIR,
        auto_generate: bool = True,
        rng: random.Random | None = None,
    ) -> None:
        self.sounds_dir = Path(sounds_dir)
        self._rng = rng or random.Random()
        self.enabled: bool = False
        self.muted: bool = False
        self._bgm_ducked: bool = False
        self._bgm_playing: bool = False
        self._last_cut_idx: int = -1
        self._sounds: dict[str, pygame.mixer.Sound] = {}

        if auto_generate:
            ensure_sound_assets(self.sounds_dir)

        self._init_mixer()
        if self.enabled:
            self._load_sounds()

    @staticmethod
    def pre_init_mixer() -> None:
        """Call before pygame.init() to lock in low-latency 44.1 kHz stereo 512-sample mixing."""
        try:
            pygame.mixer.pre_init(
                frequency=config.AUDIO_FREQ,
                size=config.AUDIO_SIZE,
                channels=config.AUDIO_CHANNELS,
                buffer=config.AUDIO_BUFFER,
            )
        except pygame.error:
            pass

    def _init_mixer(self) -> None:
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init(
                    frequency=config.AUDIO_FREQ,
                    size=config.AUDIO_SIZE,
                    channels=config.AUDIO_CHANNELS,
                    buffer=config.AUDIO_BUFFER,
                )
            pygame.mixer.set_num_channels(config.AUDIO_NUM_MIXER_CHANNELS)
            self.enabled = True
        except pygame.error:
            self.enabled = False

    def _load_sounds(self) -> None:
        for key, volume in self._SFX_VOLUMES.items():
            wav_path = self.sounds_dir / f"{key}.wav"
            if not wav_path.exists():
                continue
            try:
                snd = pygame.mixer.Sound(str(wav_path))
                snd.set_volume(volume)
                self._sounds[key] = snd
            except pygame.error:
                continue

    @property
    def bgm_ducked(self) -> bool:
        return self._bgm_ducked

    @property
    def bgm_volume(self) -> float:
        if self.muted:
            return 0.0
        return config.BGM_VOL_DUCKED if self._bgm_ducked else config.BGM_VOL_NORMAL

    def start_bgm(self, loops: int = -1) -> bool:
        """Start looping background music via pygame.mixer.music."""
        if not self.enabled:
            return False
        bgm_path = self.sounds_dir / "bgm_loop.wav"
        if not bgm_path.exists():
            return False
        try:
            pygame.mixer.music.load(str(bgm_path))
            pygame.mixer.music.set_volume(self.bgm_volume)
            pygame.mixer.music.play(loops=loops)
            self._bgm_playing = True
            return True
        except pygame.error:
            self._bgm_playing = False
            return False

    def stop_bgm(self) -> None:
        if not self.enabled:
            return
        try:
            pygame.mixer.music.stop()
        except pygame.error:
            pass
        self._bgm_playing = False

    def pause_bgm(self) -> None:
        if not self.enabled or not self._bgm_playing:
            return
        try:
            pygame.mixer.music.pause()
        except pygame.error:
            pass

    def unpause_bgm(self) -> None:
        if not self.enabled or not self._bgm_playing:
            return
        try:
            pygame.mixer.music.unpause()
            pygame.mixer.music.set_volume(self.bgm_volume)
        except pygame.error:
            pass

    def set_bgm_ducked(self, is_ducked: bool) -> None:
        """Lower BGM volume during Bomb Question overlays and restore on resume."""
        self._bgm_ducked = bool(is_ducked)
        if not self.enabled:
            return
        try:
            pygame.mixer.music.set_volume(self.bgm_volume)
        except pygame.error:
            pass

    def set_muted(self, muted: bool) -> None:
        self.muted = bool(muted)
        if not self.enabled:
            return
        try:
            pygame.mixer.music.set_volume(self.bgm_volume)
        except pygame.error:
            pass

    def toggle_mute(self) -> bool:
        self.set_muted(not self.muted)
        return self.muted

    def _play(self, key: str) -> bool:
        if not self.enabled or self.muted:
            return False
        snd = self._sounds.get(key)
        if snd is None:
            return False
        try:
            snd.play()
            return True
        except pygame.error:
            return False

    def play_cut(self) -> bool:
        """Play one of 3 pitch-varied fruit slice sounds without immediate repetition."""
        available = [i for i in (1, 2, 3) if f"cut_{i}" in self._sounds]
        if not available:
            return False
        choices = [i for i in available if i != self._last_cut_idx] or available
        picked = self._rng.choice(choices)
        self._last_cut_idx = picked
        return self._play(f"cut_{picked}")

    def play_combo(self) -> bool:
        return self._play("combo")

    def play_explosion(self) -> bool:
        return self._play("bomb_explode")

    def play_hover_tick(self) -> bool:
        return self._play("hover_tick")

    def play_button_confirm(self) -> bool:
        return self._play("button_confirm")

    def play_quiz_tick(self) -> bool:
        return self._play("quiz_tick")

    def play_quiz_correct(self) -> bool:
        return self._play("quiz_correct")

    def play_quiz_wrong(self) -> bool:
        return self._play("quiz_wrong")

    def close(self) -> None:
        self.stop_bgm()
        self._sounds.clear()
