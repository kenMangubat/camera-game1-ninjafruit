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
| Swipe across fruit | Slice one or more fruits. The glowing trail also cuts any fruit it touches. Holding still won't cut them, and only your fingertip's swipe can set off a bomb. |
| `M` | Mute or restore audio |
| `T` on the main menu | Open the personal finger trainer |
| `F3` | Show frame rates, index tracking status and calibration sample count |
| `F11` | Toggle fullscreen |
| `Esc` | Return to the menu during play or quit from the menu |

Try sweeping across three fruits near the top of their arcs to hear the combo chime. If no audio device is available, the game can run silently.

### Personal finger training

From the main menu press **T**, or launch the trainer directly with `.venv\Scripts\python.exe main.py --train`. Keep one hand and its wrist visible at your normal playing distance. Press **Space** to begin.

1. **10 holds at your usual distance** — Start with a comfortable pose. For the next nine holds, keep the white dot inside the ring and point your index in the direction of the gold arrow. Concentric rings mean point toward the camera lens. The ring turns cyan when your angle matches. Hold steady until the progress arc fills. The trainer uses your apparent palm size as a reference.
2. **6 fists** — Open your hand, then close it when prompted. Repeat with slightly different hand angles.
3. **24 straight swipes and 6 curves** — Place the white dot inside START and follow the gold guide to END. Prompts 21–26 cover four arcs and two S-curves in both directions. Trace each curve smoothly in about one or two seconds. Pass through ring 1 and then ring 2. A straight shortcut or skipped ring triggers a retry. The last two rounds are quick and fast straight swipes.
4. **8 holds farther back** — At prompt 47, face your palm toward the camera and move back until the palm-size meter reads **85% or less**. Stay at that distance for the last eight circles. The meter compares the visible width and length of your palm with the first holds. It estimates relative distance, so turning your wrist can also change the reading. Use **S** if you have limited room or the camera keeps losing your hand.

Each new run varies the circle positions and swipe endpoints. The far circles stay closer to the center so you can reach them from farther away. Resuming a saved run keeps the same targets.

Only fresh camera detections count. If tracking jumps, loses too many readings, or the gesture is too shaky, the same prompt returns with a retry cue. Keep your index straight throughout each swipe.

| Key | Action |
| --- | --- |
| **Space** | Start, pause or resume a session |
| **A** during a directional hold | Use any comfortable pointing angle for this hold. It counts as a regular hold without a direction label. |
| **R** | Repeat the previous accepted gesture |
| **N** while paused | Restart only the unfinished session |
| **S** during the far holds | Finish with the first 46 gestures and discard any partial far holds |
| **H** on the dashboard | Review the previous and proposed scores for each session. Use **Left/Right** for more pages and **H** or **Esc** to return. |
| **B** on the dashboard | Preview the previous profile version. **Enter** restores it immediately and **Esc** cancels. Sessions remain available for training. |
| **Enter** after a session | Return to the dashboard |
| **Esc** from training or the dashboard | Leave with progress saved |

#### How continuous training works

Each full session adds 54 gesture summaries. The trainer fits on 42 and permanently reserves 12 for evaluation (two usual holds, two far holds, two fists, one arc, one S-curve and four straight swipes). The reserved positions rotate by session. Earlier 46-gesture sessions and runs that skip far holds use 36 for fitting and 10 for evaluation. All sessions contribute to future fits, even when a proposed profile is declined. Holds and swipes have equal influence on the pointing center. The trainer also adjusts hold smoothing, swipe recovery, detection timing and prediction.

The dashboard compares the previous settings with the candidate on the same reserved gestures.

- **Balanced pose accuracy** averages the correct classification rates for holds, fists and swipes. **Pointing during swipes** measures how often the pose classifier recognizes a pointing finger during a completed swipe.
- **Straight motion error** and **turn prediction error** compare prediction error with the error from predicting zero movement. Lower is better. Two-frame straight swipes count for pose checks but cannot measure prediction. A dash means the measurement was unavailable.
- **Usual and far hold jitter** estimate cursor movement in pixels per frame by replaying the smoothing filters on steady holds. Lower is better. The usual filter replay uses the starting speed threshold and smoothing settings rounded to 0.01.

The trainer learns a palm-size threshold and a smoothing radius from the distance exercises. It can apply them independently if far jitter improves by at least 0.05 pixels per frame on both the latest and combined evaluation sets and the other checks pass. **DISTANCE READY** on the dashboard means the active profile contains these settings. During single-player play, press **F3** and look for **FAR** to see when the filter is active. It dampens small movements and releases on a large move or two aligned steps. It cannot increase the camera frame rate or recover a hand that is too small for detection.

The game checks the latest session separately as well as all reserved gestures together. It keeps the active settings on a tie, a regression, low pose accuracy, or insufficient evidence for a prediction change. An update needs a gain in balanced pose accuracy, a straight or turn error reduction of at least 0.01 percentage points, or at least 0.05 pixels less jitter per frame. If only the turn setting passes, the game can apply it independently to your existing profile. These checks estimate tracking quality. Fruit hits and timing changes during live play are not directly measured.

#### Hand geometry and turns during play

The tracker uses palm size and 3D joint alignment to distinguish a finger aimed toward the lens from a fingertip that jumped back to a knuckle. In menus, training and single-player play, it can recheck a doubtful reading on a rotated close-up of the same frame. The wrist and knuckles must match the original hand. If the tip is still unreliable, a brief cursor preview can follow the last visible finger joint. That preview cannot cut fruit, press buttons or supply training samples.

In dim rooms the tracker brightens shadows in its own camera feed. The background you see stays unchanged. Press **F3** to check tracking. **DIM** means shadow correction is active, **RECHECK** means the close-up confirmed the fingertip, and **TIP HOLD** means the tracker is waiting for a reliable reading. Keep your wrist visible and light the front of your hand if the tip is often hidden or blurred.

When measured motion changes direction, the game uses the validated turn setting to predict how far to move the displayed blade between camera readings. Profiles without a turn setting continue using their existing prediction. The prediction also makes up for the camera's delay. It cannot operate buttons or set off bombs, but the visible trail cuts any fruit it touches. In single-player and menus, MediaPipe's view moves with your hand so that a fast swipe stays in sight.

#### Local training files

`data/finger_training.json` holds the unfinished session. `data/finger_profile.json` stores the active version, previous settings and evaluation history. `data/finger_profile_sessions/` holds one file per complete session. The trainer reads these summaries when fitting a new profile. No photos, video or full finger paths are stored. Git ignores all three locations. Back them up together with the game closed.

Profiles from the earlier trainer remain active and become the first rollback version. Their original samples were discarded by the earlier trainer, so the dashboard counts only sessions completed with continuous training. This is one shared local profile. Training happens only in the guided trainer.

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

## License

Orchard Blade is dual-licensed under either:

- [MIT License](LICENSE-MIT)
- [Apache License, Version 2.0](LICENSE-APACHE)

at your option.
