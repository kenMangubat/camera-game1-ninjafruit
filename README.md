# Orchard Blade

Orchard Blade is a webcam-controlled fruit-slicing game. Raise your index finger to guide a glowing blade across the mirrored camera feed, then swipe through clusters of airborne fruit.

**Single-player** starts with three lives. Missing a fruit costs one life. You can let bombs fall safely. Slicing a bomb pauses the action and gives you 10 seconds to answer a question. Hold your fingertip over one choice for a full second. A correct answer resumes play with 0.75 seconds of bomb protection. A wrong answer or timeout ends the run.

| Current score when the bomb is sliced | Subject |
| --- | --- |
| 0–149 | Philippine history |
| 150–299 | Basic mathematics |
| 300 and up | Chemistry |

Each new run starts at zero. Each subject has 12 questions and its own shuffle order. Edit [data/questions.json](data/questions.json) to change questions or [src/config.py](src/config.py) to adjust the score thresholds. Restart the game to load changes.

## 1V1 split-screen duel

Choose **1V1**. Stand side by side facing one webcam. Each player should raise one index finger in their half of the mirrored view. Player 1 is on the left in cyan, Player 2 on the right in orchid. Once both hands are ready, the game counts down from three.

- The match lasts **60 seconds**. Both players start with three lives and receive the same sequence of fruit and bombs. Stay on your own side of the divider.
- Slicing a bomb pauses only your half. Your score determines your question topic. The other player and the clock keep going.
- Losing three lives or failing a question locks your score. The other player can continue. If both players are knocked out, the match ends early.
- Highest score wins, including locked scores. Equal scores tie. An unanswered question carries no penalty when the clock expires.

Either player can hold **REMATCH** or **MAIN MENU** for one second. Press **Esc** to leave a match. The tracking pause described below applies to single-player only.

## Run on Windows

Use Python 3.12 and a webcam. Open PowerShell in the project root and run the following commands for first-time setup.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe scripts\setup_assets.py
```

Setup downloads the MediaPipe hand-tracking model to `assets/models/` and generates missing WAV files in `assets/sounds/`. The first download requires internet access. Use the packages in `requirements.txt` to avoid conflicts between `pygame-ce` and `pygame` or between `opencv-contrib-python` and `opencv-python`.

Launch the game with this command on each run.

```powershell
.venv\Scripts\python.exe main.py
```

## Controls

| Input | Action |
| --- | --- |
| Raise an index finger | Position the blade. Watch for the ring around your fingertip. |
| Hold over PLAY or MENU | Select after one second. Brief detection gaps pause progress for up to 160 ms. MENU is at the top center during play. |
| Swipe across fruit | Slice one or more fruits. Holding still won't cut them. |
| `M` | Mute or restore audio |
| `T` on the main menu | Open the personal finger trainer |
| `F3` | Show frame rates, index tracking status and calibration sample count |
| `F11` | Toggle fullscreen |
| `Esc` | Return to the menu during play or quit from the menu |

Try sweeping across three fruits near the top of their arcs to hear the combo chime. If no audio device is available, the game can run silently.

### Personal finger training

From the main menu press **T**, or launch the trainer directly with `.venv\Scripts\python.exe main.py --train`. Keep one hand and its wrist visible at your normal playing distance. Press **Space** to begin.

1. **10 holds** — Point inside each cyan ring and stay there until it fills.
2. **6 fists** — Open your hand, then close it when prompted. Repeat with slightly different hand angles.
3. **30 swipes** — Place the white dot inside START. On GO, swipe to the gold target and finish inside it. The three rounds progress from smooth to quick to fast.

Only fresh camera detections count. **Space** pauses or resumes. **R** repeats the previous accepted gesture. **Esc** exits with progress saved. Press **N** while paused to discard the unfinished run and start over.

After 46 gestures the trainer fits your index pose classifier, hold smoothing, swipe recovery window and cursor prediction. It checks prediction on held-out swipes and retains the default prediction setting if the fit performs worse. The pose score measures how well gesture summaries separate pointing from fists. It does not measure how many fruits the camera will catch.

The game keeps per-gesture measurements in `data/finger_training.json` until training succeeds. It saves the fitted profile and aggregate results in `data/finger_profile.json` and loads them automatically on startup. Both files are excluded from Git. No photos, video or full finger paths are stored. To restore defaults, close the game and rename the profile file.

### Calibrating fast swipes

Choose **PLAY** and keep your index finger straight, with your wrist in view. Sweep slowly from side to side during the five-second countdown. This short warmup adjusts the active profile in memory. Without a saved profile, the game starts from four example poses from AI Finger Counter. MediaPipe's underlying hand detector stays unchanged.

Press **F3** to check that the calibration count increases. **LIVE** means MediaPipe sees your fingertip. **IMAGE MATCH** and **PREDICTING** help the blade stay visible during brief gaps. The game checks motion continuity for 120 ms by default, up to 180 ms with a personal profile. For longer gaps up to 650 ms, personal tracking can also confirm a swipe if two measured extended-finger positions and intervening camera motion agree. It checks low-resolution frames in memory and discards them. Try brighter lighting to reduce motion blur.

If the game loses your finger, fruit stops moving until tracking returns. After a tracking pause of at least 120 ms, fruit that falls during the first 0.35 seconds back costs no lives and earns no points. The bomb quiz still has its own 10-second deadline.

## Troubleshooting

- **No camera feed** — Close other apps using the webcam and check that Windows allows desktop apps to access it. The default camera index is `0` in [src/config.py](src/config.py).
- **Missing or damaged tracking model** — Run `.venv\Scripts\python.exe scripts\setup_assets.py --force-model` to download a fresh copy.
- **Missing sounds** — Rerun `scripts\setup_assets.py` using the setup command above. Add `--force-sounds` only if you want to replace all default WAV files.

## Development

Run the automated tests from the project root.

```powershell
.venv\Scripts\python.exe -m pytest -q
```

The tests cover collision detection, camera mapping, finger tracking, slicing physics, sprite overrides, and audio. To check live alignment, move your fingertip toward each corner of the camera view and watch whether the ring follows it.

The game draws its sprites at startup. To replace a sprite, put a transparent PNG in `assets/images/` named `melon.png`, `tangelo.png`, `mango.png`, `kiwi.png`, `berry.png`, or `bomb.png`, then restart the game.

## Project references

- [Architecture](ARCHITECTURE.md) covers the camera pipeline, collision math, and planned game states.
- [UI design](UI_DESIGN.md) specifies the artwork, controls, and screen layouts.
- [Implementation plan](TASKS.md) lists the build phases and acceptance checks.
