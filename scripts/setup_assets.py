"""Downloads hand_landmarker.task and synthesizes missing sounds. (Tasks 1, 4)"""
from __future__ import annotations

import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT_DIR / "assets" / "models"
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


def main() -> int:
    try:
        ensure_hand_landmarker_model()
    except RuntimeError as exc:
        print(f"[setup_assets] ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
