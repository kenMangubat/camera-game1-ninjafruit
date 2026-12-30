"""Downloads hand_landmarker.task and synthesizes missing sounds. (Tasks 1, 4)"""
from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.audio.sound_generator import SOUND_FILENAMES, ensure_sound_assets  # noqa: E402

MODELS_DIR = ROOT_DIR / "assets" / "models"
SOUNDS_DIR = ROOT_DIR / "assets" / "sounds"
MODEL_PATH = MODELS_DIR / "hand_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
    "hand_landmarker/float16/latest/hand_landmarker.task"
)


def ensure_hand_landmarker_model(force: bool = False) -> Path:
    """Download the official MediaPipe HandLandmarker float16 model if missing."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 1_000_000 and not force:
        print(f"[setup_assets] Model already present: {MODEL_PATH} ({MODEL_PATH.stat().st_size:,} bytes)")
        return MODEL_PATH

    tmp_path = MODEL_PATH.with_suffix(".task.part")
    print(f"[setup_assets] Downloading MediaPipe HandLandmarker model from:\n  {MODEL_URL}")
    try:
        urllib.request.urlretrieve(MODEL_URL, tmp_path)
    except (urllib.error.URLError, OSError) as exc:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"Failed to download hand_landmarker.task: {exc}\n"
            f"You can download it manually from:\n  {MODEL_URL}\n"
            f"and place it at:\n  {MODEL_PATH}"
        ) from exc

    size = tmp_path.stat().st_size
    if size < 1_000_000:
        tmp_path.unlink(missing_ok=True)
        raise RuntimeError(
            f"Downloaded model appears incomplete ({size} bytes). Check network access and retry."
        )

    tmp_path.replace(MODEL_PATH)
    print(f"[setup_assets] Saved model to {MODEL_PATH} ({size:,} bytes)")
    return MODEL_PATH


def ensure_all_sounds(force: bool = False) -> list[Path]:
    """Synthesize any missing WAV assets into assets/sounds/."""
    generated = ensure_sound_assets(SOUNDS_DIR, force=force)
    if generated:
        print(f"[setup_assets] Synthesized {len(generated)} WAV file(s) in {SOUNDS_DIR}:")
        for path in generated:
            print(f"  - {path.name} ({path.stat().st_size:,} bytes)")
    else:
        print(f"[setup_assets] All {len(SOUND_FILENAMES)} WAV files already present in {SOUNDS_DIR}")
    return generated


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap Orchard Blade model and sound assets.")
    parser.add_argument("--force-model", action="store_true", help="Re-download hand_landmarker.task.")
    parser.add_argument("--force-sounds", action="store_true", help="Regenerate all default WAV files.")
    args = parser.parse_args(argv)

    try:
        ensure_hand_landmarker_model(force=args.force_model)
        ensure_all_sounds(force=args.force_sounds)
    except RuntimeError as exc:
        print(f"[setup_assets] ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
