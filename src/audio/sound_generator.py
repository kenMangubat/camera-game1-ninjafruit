"""Synthesizes missing WAV files into assets/sounds/. See ARCHITECTURE.md 9.3. (Task 4)"""
from __future__ import annotations

from pathlib import Path
import wave

import numpy as np

from src import config

SAMPLE_RATE = config.AUDIO_FREQ

SOUND_FILENAMES: tuple[str, ...] = (
    "cut_1.wav",
    "cut_2.wav",
    "cut_3.wav",
    "combo.wav",
    "bomb_explode.wav",
    "hover_tick.wav",
    "button_confirm.wav",
    "quiz_tick.wav",
    "quiz_correct.wav",
    "quiz_wrong.wav",
    "bgm_loop.wav",
)


def _fft_filter(
    signal: np.ndarray,
    sr: int,
    low_hz: float | None = None,
    high_hz: float | None = None,
    order: float = 4.0,
) -> np.ndarray:
    """Smooth frequency-domain low-pass, high-pass, or band-pass filter."""
    n = len(signal)
    if n == 0:
        return signal
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    spec = np.fft.rfft(signal)
    gain = np.ones_like(freqs)
    if low_hz is not None and low_hz > 0.0:
        # Smooth Butterworth-style high-pass magnitude response
        ratio = np.divide(low_hz, np.maximum(freqs, 1e-6))
        gain *= 1.0 / np.sqrt(1.0 + ratio ** (2.0 * order))
        gain[0] = 0.0
    if high_hz is not None and high_hz > 0.0:
        ratio = freqs / high_hz
        gain *= 1.0 / np.sqrt(1.0 + ratio ** (2.0 * order))
    return np.fft.irfft(spec * gain, n=n)


def _apply_edge_fades(
    left: np.ndarray, right: np.ndarray, sr: int, fade_in_ms: float = 2.0, fade_out_ms: float = 6.0
) -> tuple[np.ndarray, np.ndarray]:
    """Prevent clicks at the start and end of one-shot SFX."""
    n = len(left)
    fi = min(n // 2, max(1, int(sr * fade_in_ms / 1000.0)))
    fo = min(n // 2, max(1, int(sr * fade_out_ms / 1000.0)))
    env = np.ones(n, dtype=np.float64)
    env[:fi] = np.linspace(0.0, 1.0, fi)
    env[-fo:] = np.linspace(1.0, 0.0, fo)
    return left * env, right * env


def _normalize_stereo(
    left: np.ndarray, right: np.ndarray, target_peak: float = 0.88
) -> tuple[np.ndarray, np.ndarray]:
    left = left - float(np.mean(left))
    right = right - float(np.mean(right))
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-9)
    scale = target_peak / peak if peak > 0.0 else 1.0
    return left * scale, right * scale


def _write_stereo_wav(path: Path, left: np.ndarray, right: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    left_c = np.clip(left, -1.0, 1.0)
    right_c = np.clip(right, -1.0, 1.0)
    interleaved = np.empty(left_c.size * 2, dtype=np.int16)
    interleaved[0::2] = np.round(left_c * 32767.0).astype(np.int16)
    interleaved[1::2] = np.round(right_c * 32767.0).astype(np.int16)

    tmp = path.with_suffix(".wav.tmp")
    with wave.open(str(tmp), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)  # 16-bit PCM
        wf.setframerate(sr)
        wf.writeframes(interleaved.tobytes())
    tmp.replace(path)


def _pan_stereo(mono: np.ndarray, pan: float) -> tuple[np.ndarray, np.ndarray]:
    """Constant-power pan where pan in [-1.0 (left), +1.0 (right)]."""
    angle = (np.clip(pan, -1.0, 1.0) + 1.0) * (np.pi * 0.25)
    return mono * np.cos(angle), mono * np.sin(angle)


def _midi_to_hz(midi: float) -> float:
    return 440.0 * (2.0 ** ((midi - 69.0) / 12.0))


def _synth_cut(pitch_scale: float, seed: int, sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Crisp blade whoosh layered with a juicy fruit pop and bright droplet shimmer."""
    rng = np.random.default_rng(seed)
    dur = 0.24
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False)

    # Layer 1: Blade whoosh (shaped stereo white noise with fast snap)
    noise_l = rng.standard_normal(n)
    noise_r = rng.standard_normal(n)
    whoosh_env = (1.0 - np.exp(-t / 0.005)) * np.exp(-t / 0.052)
    whoosh_l = _fft_filter(noise_l, sr, low_hz=1500.0 * pitch_scale, high_hz=6200.0) * whoosh_env * 0.52
    whoosh_r = _fft_filter(noise_r, sr, low_hz=1650.0 * pitch_scale, high_hz=6500.0) * whoosh_env * 0.52

    # Layer 2: Wet fruit slice pop (up-then-down pitch-swept resonant tone)
    f_pop = (420.0 + 980.0 * np.exp(-((t - 0.018) / 0.022) ** 2)) * pitch_scale
    phase_pop = 2.0 * np.pi * np.cumsum(f_pop) / sr
    pop_env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / 0.058)
    pop = (np.sin(phase_pop) + 0.35 * np.sin(2.0 * phase_pop)) * pop_env * 0.65

    # Layer 3: Secondary juicy droplet chirp (+35 ms)
    t2 = np.maximum(0.0, t - 0.034)
    active2 = (t >= 0.034).astype(np.float64)
    f_drop = (760.0 + 620.0 * (1.0 - np.exp(-t2 / 0.035))) * pitch_scale
    phase_drop = 2.0 * np.pi * np.cumsum(f_drop) / sr
    drop_env = active2 * (1.0 - np.exp(-t2 / 0.004)) * np.exp(-t2 / 0.042)
    droplet = np.sin(phase_drop) * drop_env * 0.34

    # Layer 4: Delicate crystalline slice overtone
    sparkle_env = (1.0 - np.exp(-t / 0.002)) * np.exp(-t / 0.048)
    sparkle = np.sin(2.0 * np.pi * 2093.0 * pitch_scale * t) * sparkle_env * 0.14

    drop_l, drop_r = _pan_stereo(droplet, 0.22 if seed % 2 == 0 else -0.22)
    left = whoosh_l + pop + drop_l + sparkle
    right = whoosh_r + pop + drop_r + sparkle
    left, right = _apply_edge_fades(left, right, sr, fade_in_ms=1.5, fade_out_ms=12.0)
    return _normalize_stereo(left, right, target_peak=0.86)


def _synth_combo(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Bright ascending pentatonic chime triad for 3+ multi-fruit combos."""
    dur = 0.56
    n = int(sr * dur)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    notes_midi = (72, 76, 79, 84)  # C5 -> E5 -> G5 -> C6
    pans = (-0.45, -0.15, 0.15, 0.45)
    for i, (midi, pan) in enumerate(zip(notes_midi, pans)):
        start = int(i * 0.052 * sr)
        length = n - start
        t = np.arange(length, dtype=np.float64) / sr
        freq = _midi_to_hz(midi)
        env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t / 0.20)
        tone = (
            0.70 * np.sin(2.0 * np.pi * freq * t)
            + 0.22 * np.sin(2.0 * np.pi * freq * 2.0 * t) * np.exp(-t / 0.10)
            + 0.10 * np.sin(2.0 * np.pi * freq * 3.0 * t) * np.exp(-t / 0.06)
        ) * env
        nl, nr = _pan_stereo(tone, pan)
        left[start:] += nl
        right[start:] += nr

    left, right = _apply_edge_fades(left, right, sr, fade_in_ms=2.0, fade_out_ms=25.0)
    return _normalize_stereo(left, right, target_peak=0.86)


def _synth_bomb_explode(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Punchy sub-bass drop + filtered blast noise + metallic alarm gong."""
    rng = np.random.default_rng(404)
    dur = 1.15
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False)

    # Layer 1: Sub-bass pitch drop (125 Hz -> 26 Hz) with warm saturation
    f_sub = 26.0 + 99.0 * np.exp(-t / 0.14)
    phase_sub = 2.0 * np.pi * np.cumsum(f_sub) / sr
    sub_env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / 0.34)
    sub = np.tanh(2.4 * np.sin(phase_sub) * sub_env) * 0.90

    # Layer 2: Low-rumble blast & crackle debris
    raw_l = rng.standard_normal(n)
    raw_r = rng.standard_normal(n)
    rumble_env = (1.0 - np.exp(-t / 0.004)) * np.exp(-t / 0.32)
    debris_env = (1.0 - np.exp(-t / 0.002)) * np.exp(-t / 0.14)
    rumble_l = _fft_filter(raw_l, sr, low_hz=35.0, high_hz=680.0) * rumble_env * 1.15
    rumble_r = _fft_filter(raw_r, sr, low_hz=35.0, high_hz=680.0) * rumble_env * 1.15
    debris_l = _fft_filter(raw_l, sr, low_hz=1100.0, high_hz=4500.0) * debris_env * 0.55
    debris_r = _fft_filter(raw_r, sr, low_hz=1100.0, high_hz=4500.0) * debris_env * 0.55

    # Layer 3: Metallic quiz-gong resonance signaling the incoming question modal
    gong_env = (1.0 - np.exp(-t / 0.025)) * np.exp(-t / 0.52)
    gong = (
        0.55 * np.sin(2.0 * np.pi * 220.0 * t)
        + 0.35 * np.sin(2.0 * np.pi * 311.13 * t)
        + 0.20 * np.sin(2.0 * np.pi * 622.25 * t) * np.exp(-t / 0.24)
    ) * gong_env * 0.26

    left = np.tanh((sub + rumble_l + debris_l + gong) * 0.85)
    right = np.tanh((sub + rumble_r + debris_r + gong) * 0.85)
    left, right = _apply_edge_fades(left, right, sr, fade_in_ms=1.5, fade_out_ms=45.0)
    return _normalize_stereo(left, right, target_peak=0.92)


def _synth_hover_tick(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Soft tactile marimba pip on dwell entry."""
    dur = 0.075
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False)
    f0 = 659.25  # E5
    env = (1.0 - np.exp(-t / 0.002)) * np.exp(-t / 0.020)
    bar_hit = np.sin(2.0 * np.pi * f0 * 4.0 * t) * np.exp(-t / 0.007) * 0.25
    mono = (np.sin(2.0 * np.pi * f0 * t) * 0.85 + bar_hit) * env
    left, right = _apply_edge_fades(mono, mono, sr, fade_in_ms=1.5, fade_out_ms=8.0)
    return _normalize_stereo(left, right, target_peak=0.72)


def _synth_button_confirm(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Crisp two-tone confirm chime when a 1.0s hover completes."""
    dur = 0.30
    n = int(sr * dur)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    for idx, (midi, delay, pan) in enumerate(((79, 0.0, -0.2), (86, 0.068, 0.2))):  # G5 -> D6
        start = int(delay * sr)
        t = np.arange(n - start, dtype=np.float64) / sr
        f = _midi_to_hz(midi)
        env = (1.0 - np.exp(-t / 0.003)) * np.exp(-t / (0.09 if idx == 0 else 0.14))
        tone = (
            0.78 * np.sin(2.0 * np.pi * f * t)
            + 0.22 * np.sin(2.0 * np.pi * f * 2.0 * t) * np.exp(-t / 0.06)
        ) * env
        nl, nr = _pan_stereo(tone, pan)
        left[start:] += nl
        right[start:] += nr

    left, right = _apply_edge_fades(left, right, sr, fade_in_ms=1.5, fade_out_ms=18.0)
    return _normalize_stereo(left, right, target_peak=0.82)


def _synth_quiz_tick(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Urgent crisp clock tick for the last 3 seconds of the quiz countdown."""
    dur = 0.09
    n = int(sr * dur)
    t = np.linspace(0.0, dur, n, endpoint=False)
    env = (1.0 - np.exp(-t / 0.001)) * np.exp(-t / 0.016)
    click = (
        0.75 * np.sin(2.0 * np.pi * 1180.0 * t)
        + 0.40 * np.sin(2.0 * np.pi * 2360.0 * t) * np.exp(-t / 0.008)
    ) * env
    left, right = _apply_edge_fades(click, click, sr, fade_in_ms=1.0, fade_out_ms=10.0)
    return _normalize_stereo(left, right, target_peak=0.84)


def _synth_quiz_correct(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Uplifting ascending major triad fanfare when defusing a bomb."""
    dur = 0.58
    n = int(sr * dur)
    left = np.zeros(n, dtype=np.float64)
    right = np.zeros(n, dtype=np.float64)

    for i, (midi, delay, pan) in enumerate(
        ((64, 0.0, -0.35), (68, 0.075, -0.10), (71, 0.150, 0.15), (76, 0.225, 0.35))
    ):  # E4 -> G#4 -> B4 -> E5
        start = int(delay * sr)
        t = np.arange(n - start, dtype=np.float64) / sr
        f = _midi_to_hz(midi)
        decay = 0.26 if i == 3 else 0.16
        env = (1.0 - np.exp(-t / 0.005)) * np.exp(-t / decay)
        tone = (
            0.68 * np.sin(2.0 * np.pi * f * t)
            + 0.24 * np.sin(2.0 * np.pi * f * 2.0 * t)
            + 0.10 * np.sin(2.0 * np.pi * f * 3.0 * t) * np.exp(-t / 0.09)
        ) * env
        nl, nr = _pan_stereo(tone, pan)
        left[start:] += nl
        right[start:] += nr

    left, right = _apply_edge_fades(left, right, sr, fade_in_ms=2.0, fade_out_ms=30.0)
    return _normalize_stereo(left, right, target_peak=0.88)


def _synth_quiz_wrong(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Dramatic descending two-note synth buzzer sting on wrong answer or timeout."""
    dur = 0.68
    n = int(sr * dur)
    mono = np.zeros(n, dtype=np.float64)

    segments = ((0.0, 0.22, 311.13, 293.66), (0.20, 0.66, 220.0, 178.0))  # Eb4 -> A3 droop
    for t0, t1, f_start, f_end in segments:
        s0, s1 = int(t0 * sr), min(n, int(t1 * sr))
        seg_len = s1 - s0
        t = np.arange(seg_len, dtype=np.float64) / sr
        freq = np.linspace(f_start, f_end, seg_len)
        phase = 2.0 * np.pi * np.cumsum(freq) / sr
        # Band-limited warm sawtooth via first 5 harmonics
        wave_seg = sum((1.0 / k) * np.sin(k * phase) for k in range(1, 6))
        env = (1.0 - np.exp(-t / 0.008)) * np.exp(-t / (0.18 if t0 == 0.0 else 0.30))
        mono[s0:s1] += wave_seg * env

    filtered = _fft_filter(mono, sr, low_hz=70.0, high_hz=1800.0)
    left, right = _apply_edge_fades(filtered, filtered, sr, fade_in_ms=2.0, fade_out_ms=35.0)
    return _normalize_stereo(left, right, target_peak=0.88)


def _add_wrapped(buf: np.ndarray, start_idx: int, chunk: np.ndarray) -> None:
    """Add chunk into circular buffer so decay tails wrap seamlessly across the loop seam."""
    total = len(buf)
    idx = (start_idx + np.arange(len(chunk))) % total
    np.add.at(buf, idx, chunk)


def _synth_bgm_loop(sr: int = SAMPLE_RATE) -> tuple[np.ndarray, np.ndarray]:
    """Seamless 24.0-second (16-bar @ 160 BPM) upbeat stereo marimba & synth-bass arcade loop."""
    rng = np.random.default_rng(2026)
    bpm = 160.0
    beat_s = 60.0 / bpm  # 0.375 s
    bar_s = 4.0 * beat_s  # 1.500 s
    num_bars = 16
    total_s = num_bars * bar_s  # 24.000 s exact
    total_samples = int(round(total_s * sr))

    left = np.zeros(total_samples, dtype=np.float64)
    right = np.zeros(total_samples, dtype=np.float64)

    # 16-bar uplifting arcade progression in C major:
    # Phrase A (bars 0-3): C - G - Am - F
    # Phrase A' (bars 4-7): C - G - F - G
    # Phrase B (bars 8-11): Am - F - C - G
    # Phrase A'' (bars 12-15): F - G - Am - G (resolves cleanly back into bar 0 C!)
    chords = (
        (48, (60, 64, 67)),  # C
        (43, (59, 62, 67)),  # G
        (45, (60, 64, 69)),  # Am
        (41, (60, 65, 69)),  # F
        (48, (60, 64, 67)),  # C
        (43, (59, 62, 67)),  # G
        (41, (60, 65, 69)),  # F
        (43, (59, 62, 67)),  # G
        (45, (60, 64, 69)),  # Am
        (41, (60, 65, 69)),  # F
        (48, (60, 64, 67)),  # C
        (43, (59, 62, 67)),  # G
        (41, (60, 65, 69)),  # F
        (43, (59, 62, 67)),  # G
        (45, (60, 64, 69)),  # Am
        (43, (59, 62, 67)),  # G
    )

    # Bouncy pentatonic marimba motif (beat offset within bar, midi note)
    bar_melody_patterns = (
        ((0.0, 72), (0.5, 76), (1.0, 79), (2.0, 76), (2.5, 74), (3.0, 72)),
        ((0.0, 74), (1.0, 79), (1.5, 81), (2.0, 79), (3.0, 74), (3.5, 76)),
        ((0.0, 72), (0.5, 76), (1.5, 81), (2.0, 79), (2.5, 76), (3.0, 72)),
        ((0.0, 74), (0.5, 72), (1.0, 76), (2.0, 79), (3.0, 76), (3.5, 74)),
    )

    # Pre-render tiny percussion prototypes
    kick_len = int(0.14 * sr)
    tk = np.arange(kick_len, dtype=np.float64) / sr
    f_kick = 48.0 + 92.0 * np.exp(-tk / 0.028)
    kick = np.sin(2.0 * np.pi * np.cumsum(f_kick) / sr) * np.exp(-tk / 0.055) * 0.34

    hat_len = int(0.045 * sr)
    th = np.arange(hat_len, dtype=np.float64) / sr
    hat_raw = rng.standard_normal(hat_len)
    hat = _fft_filter(hat_raw, sr, low_hz=5800.0, high_hz=12000.0) * np.exp(-th / 0.014) * 0.11

    pad_len = int((bar_s + 0.25) * sr)
    tp = np.arange(pad_len, dtype=np.float64) / sr
    pad_env = np.minimum(1.0, tp / 0.12) * np.exp(-np.maximum(0.0, tp - bar_s * 0.72) / 0.22)

    bass_len = int(0.34 * sr)
    tb = np.arange(bass_len, dtype=np.float64) / sr
    bass_env = (1.0 - np.exp(-tb / 0.006)) * np.exp(-tb / 0.15)

    marimba_len = int(0.30 * sr)
    tm = np.arange(marimba_len, dtype=np.float64) / sr
    marimba_env = (1.0 - np.exp(-tm / 0.003)) * np.exp(-tm / 0.095)
    marimba_bar_env = np.exp(-tm / 0.014)

    for bar_idx, (bass_midi, triad) in enumerate(chords):
        bar_start = int(round(bar_idx * bar_s * sr))

        # 1. Warm stereo chord pad
        pad_l = np.zeros(pad_len, dtype=np.float64)
        pad_r = np.zeros(pad_len, dtype=np.float64)
        for v_idx, midi in enumerate(triad):
            f = _midi_to_hz(midi)
            # Subtle detune for lush stereo width
            tone_l = np.sin(2.0 * np.pi * (f * 0.9985) * tp)
            tone_r = np.sin(2.0 * np.pi * (f * 1.0015) * tp)
            pad_l += tone_l * 0.065
            pad_r += tone_r * 0.065
        _add_wrapped(left, bar_start, pad_l * pad_env)
        _add_wrapped(right, bar_start, pad_r * pad_env)

        # 2. Bouncy synth bass on beats 0, 1.5, 2, 3
        for beat_off, octave_shift in ((0.0, 0), (1.5, 12), (2.0, 0), (3.0, 7)):
            pos = bar_start + int(round(beat_off * beat_s * sr))
            f_b = _midi_to_hz(bass_midi + octave_shift)
            b_wave = (
                0.78 * np.sin(2.0 * np.pi * f_b * tb)
                + 0.22 * np.sin(2.0 * np.pi * f_b * 2.0 * tb) * np.exp(-tb / 0.06)
            ) * bass_env * 0.28
            _add_wrapped(left, pos, b_wave)
            _add_wrapped(right, pos, b_wave)

        # 3. Marimba lead melody (shifts slightly brighter on bars 8-11)
        pattern = bar_melody_patterns[bar_idx % len(bar_melody_patterns)]
        transpose = 0 if bar_idx < 8 else (2 if bar_idx < 12 else 0)
        for m_idx, (beat_off, midi) in enumerate(pattern):
            pos = bar_start + int(round(beat_off * beat_s * sr))
            f_m = _midi_to_hz(midi + transpose)
            note = (
                0.82 * np.sin(2.0 * np.pi * f_m * tm)
                + 0.20 * np.sin(2.0 * np.pi * f_m * 4.0 * tm) * marimba_bar_env
            ) * marimba_env * 0.24
            pan = -0.28 if m_idx % 2 == 0 else 0.28
            nl, nr = _pan_stereo(note, pan)
            _add_wrapped(left, pos, nl)
            _add_wrapped(right, pos, nr)

        # 4. Crisp percussion (kick on beats 0 & 2, soft shaker hats on off-beats)
        for kick_beat in (0.0, 2.0):
            pos = bar_start + int(round(kick_beat * beat_s * sr))
            _add_wrapped(left, pos, kick)
            _add_wrapped(right, pos, kick)
        for hat_beat in (0.5, 1.5, 2.5, 3.5):
            pos = bar_start + int(round(hat_beat * beat_s * sr))
            pan = 0.25 if hat_beat in (0.5, 2.5) else -0.25
            hl, hr = _pan_stereo(hat, pan)
            _add_wrapped(left, pos, hl)
            _add_wrapped(right, pos, hr)

    # Gentle high-frequency polish & normalization (no edge fade needed because tails wrapped!)
    return _normalize_stereo(left, right, target_peak=0.78)


def _generators():
    return {
        "cut_1.wav": lambda: _synth_cut(1.00, seed=101),
        "cut_2.wav": lambda: _synth_cut(1.13, seed=202),
        "cut_3.wav": lambda: _synth_cut(0.90, seed=303),
        "combo.wav": _synth_combo,
        "bomb_explode.wav": _synth_bomb_explode,
        "hover_tick.wav": _synth_hover_tick,
        "button_confirm.wav": _synth_button_confirm,
        "quiz_tick.wav": _synth_quiz_tick,
        "quiz_correct.wav": _synth_quiz_correct,
        "quiz_wrong.wav": _synth_quiz_wrong,
        "bgm_loop.wav": _synth_bgm_loop,
    }


def ensure_sound_assets(
    sounds_dir: Path = config.SOUNDS_DIR,
    force: bool = False,
) -> list[Path]:
    """Synthesize any missing WAV files into sounds_dir without overwriting custom files."""
    sounds_dir = Path(sounds_dir)
    sounds_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []
    for filename, synth_fn in _generators().items():
        target = sounds_dir / filename
        if not force and target.exists() and target.stat().st_size > 44:
            continue
        left, right = synth_fn()
        _write_stereo_wav(target, left, right, SAMPLE_RATE)
        generated.append(target)
    return generated
