# Orchard Blade

Orchard Blade is a webcam-controlled fruit-slicing game. Raise your index finger to guide a glowing blade across the mirrored camera feed, then swipe through clusters of airborne fruit.

**Current build through Phase 4** — The playable sandbox includes hand tracking, five fruit types, directional cuts, juice effects, looping music, and sound effects. Bombs are visual only.

**Phase 5 is in progress.** The UI theme, main menu, and buttons activated by holding a finger in place for one second are under development. Scored runs, trivia, and split-screen matches are planned for later phases.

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

## Sandbox controls

| Input | Action |
| --- | --- |
| Raise an index finger | Position the blade. Watch for the ring around your fingertip. |
| Swipe across fruit | Slice one or more fruits. Holding still won't cut them. |
| `M` | Mute or restore audio |
| `F11` | Toggle fullscreen |
| `Esc` | Quit |

Try sweeping across three fruits near the top of their arcs to hear the combo chime. If no audio device is available, the game can run silently.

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
