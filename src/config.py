"""Tuning constants: screen size, physics, dwell timing, difficulty, audio. See ARCHITECTURE.md 9.1. (Task 1)"""
from __future__ import annotations

from pathlib import Path
import sys


def resolve_app_dirs(
    *,
    frozen: bool | None = None,
    executable: str | Path | None = None,
    meipass: str | Path | None = None,
) -> tuple[Path, Path, Path]:
    """Return (root_dir, assets_dir, data_dir) for both source runs and PyInstaller .exe builds."""
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frozen:
        exe_path = Path(executable if executable is not None else sys.executable).resolve()
        root_dir = exe_path.parent
        bundle_raw = meipass if meipass is not None else getattr(sys, "_MEIPASS", None)
        bundle_dir = Path(bundle_raw).resolve() if bundle_raw else root_dir
        local_assets = root_dir / "assets"
        assets_dir = local_assets if local_assets.exists() else (bundle_dir / "assets")
        data_dir = root_dir / "data"
        return root_dir, assets_dir, data_dir
    root_dir = Path(__file__).resolve().parent.parent
    return root_dir, root_dir / "assets", root_dir / "data"


# ---------------------------------------------------------------------------
# Project Paths
# ---------------------------------------------------------------------------
ROOT_DIR, ASSETS_DIR, DATA_DIR = resolve_app_dirs()
MODELS_DIR = ASSETS_DIR / "models"
FONTS_DIR = ASSETS_DIR / "fonts"
IMAGES_DIR = ASSETS_DIR / "images"
SOUNDS_DIR = ASSETS_DIR / "sounds"

HAND_MODEL_PATH = MODELS_DIR / "hand_landmarker.task"
APP_ICON_PNG_PATH = IMAGES_DIR / "app_icon.png"
APP_ICON_ICO_PATH = IMAGES_DIR / "app_icon.ico"
QUESTIONS_PATH = DATA_DIR / "questions.json"
FINGER_PROFILE_PATH = DATA_DIR / "finger_profile.json"
FINGER_PROGRESS_PATH = DATA_DIR / "finger_training.json"

# ---------------------------------------------------------------------------
# Display & Main Loop
# ---------------------------------------------------------------------------
WINDOW_TITLE = "Orchard Blade"
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720
SPLIT_X = SCREEN_WIDTH // 2
TARGET_FPS = 60
MAX_DT = 0.05
DEFAULT_FULLSCREEN = True

# ---------------------------------------------------------------------------
# Camera & MediaPipe Hand Landmarker
# ---------------------------------------------------------------------------
CAMERA_INDEX = 0
CAMERA_REQ_WIDTH = 640
CAMERA_REQ_HEIGHT = 480
CAMERA_REQ_FPS = 60
CAMERA_STALE_TIMEOUT_S = 1.5
CAMERA_RETRY_INTERVAL_S = 2.0

MP_SINGLE_HANDS = 1
MP_NUM_HANDS = 4
MP_MIN_DETECTION_CONF = 0.35
MP_MIN_PRESENCE_CONF = 0.30
MP_MIN_TRACKING_CONF = 0.28
INDEX_FINGER_TIP_ID = 8
OPENCV_THREADS = 1

# ---------------------------------------------------------------------------
# Finger Tracking & Slicing
# ---------------------------------------------------------------------------
MAX_TRACK_MATCH_DIST = 820.0
TRACK_LOST_TIMEOUT_S = 0.14
SWIPE_RECOVERY_S = 0.12
SWIPE_DISPLAY_GRACE_S = 0.22
SWIPE_MIN_SPEED = 650.0
SWIPE_MAX_RECOVERY_SPEED = 32000.0
SWIPE_MAX_LEAD_PX = 170.0
SWIPE_TEMPLATE_MIN_SCORE = 0.72
SWIPE_TEMPLATE_MIN_MARGIN = 0.08
# Moving window that keeps a fast hand inside the landmark crop
FOLLOW_MIN_SCORE = 0.45
FOLLOW_MIN_GAIN = 0.06
FOLLOW_MIN_SHIFT = 0.09  # fraction of the hand size
FOLLOW_WINDOW = 1.45  # close-up side relative to the hand
FOLLOW_RECENTER = 0.03  # largest drift correction per reading
FOLLOW_TIMEOUT_S = 0.40
FOLLOW_RETRY_NS = 45_000_000  # oldest frame still worth a second look
SMOOTH_ALPHA_MIN = 0.52
SMOOTH_ALPHA_MAX = 1.00
SMOOTH_SPEED_LOW = 80.0
SMOOTH_SPEED_HIGH = 420.0
BLADE_TRAIL_MAX_POINTS = 14
BLADE_TRAIL_MAX_AGE_S = 0.18

TAIL_CIRCLE_SPACING_PX = 10.0
TAIL_CIRCLE_LIFETIME_S = 0.17
MAX_TAIL_CIRCLES = 48
MAX_SAMPLE_LATENCY_S = 0.12

BLADE_RADIUS = 6.0
BLADE_BODY_RADIUS = 8.5
BLADE_TRAIL_MIN_LENGTH_PX = 24.0  # shorter trails are only hand tremor
MIN_SLICE_SPEED = 140.0
DIVIDER_MARGIN_PX = 2.0

# ---------------------------------------------------------------------------
# Hover Buttons & Quiz Timing
# ---------------------------------------------------------------------------
HOVER_DWELL_S = 1.00
HOVER_WARMUP_S = 0.40
HOVER_COYOTE_DECAY = 2.50
HOVER_HYSTERESIS_PX = 14
HOVER_DROPOUT_GRACE_S = 0.16

QUIZ_MATH_SCORE = 150
QUIZ_CHEMISTRY_SCORE = 300
QUIZ_DURATION_S = 10.0
POST_QUIZ_BOMB_GRACE_S = 0.75
QUIZ_RESUME_BEAT_S = 0.45
QUIZ_FAIL_REVEAL_S = 0.90

CALIBRATION_DURATION_S = 5.0
CALIBRATION_FLICKER_GRACE_S = 0.25
CALIBRATION_GO_BANNER_S = 0.40

# ---------------------------------------------------------------------------
# Gameplay Physics & Scoring
# ---------------------------------------------------------------------------
BASE_GRAVITY = 980.0
FRUIT_BASE_SCORE = 10
COMBO_MIN_COUNT = 3
COMBO_WINDOW_S = 0.22
SP_START_LIVES = 3
MATCH_1V1_DURATION_S = 60.0
MAX_PARTICLES_PER_ARENA = 140

# ---------------------------------------------------------------------------
# Audio
# ---------------------------------------------------------------------------
AUDIO_FREQ = 44100
AUDIO_SIZE = -16
AUDIO_CHANNELS = 2
AUDIO_BUFFER = 512
AUDIO_NUM_MIXER_CHANNELS = 16
BGM_VOL_NORMAL = 0.28
BGM_VOL_DUCKED = 0.12

# ---------------------------------------------------------------------------
# Color Palette (UI_DESIGN.md §2)
# ---------------------------------------------------------------------------
BG_TWILIGHT_WASH = (11, 16, 33, 158)
BG_FALLBACK_DARK = (15, 23, 42)
PANEL_GLASS = (17, 24, 39, 218)
PANEL_GLASS_HOVER = (30, 41, 59, 238)
PANEL_BORDER = (51, 65, 85)
TEXT_PRIMARY = (248, 250, 252)
TEXT_SECONDARY = (148, 163, 184)
TEXT_OUTLINE = (9, 13, 22)

BLADE_P1_CORE = (236, 254, 255)
BLADE_P1_GLOW = (34, 211, 238)
BLADE_P2_CORE = (253, 244, 255)
BLADE_P2_GLOW = (232, 121, 249)

ACCENT_PLAY = (16, 185, 129)
ACCENT_1V1 = (139, 92, 246)
ACCENT_DANGER = (239, 68, 68)
ACCENT_GOLD = (251, 191, 36)
