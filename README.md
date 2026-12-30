# Orchard Blade

Camera-controlled fruit-slicing and trivia game (Python, OpenCV, MediaPipe, pygame-ce).

## Setup (Windows, Python 3.12)

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe scripts\setup_assets.py
.venv\Scripts\python.exe main.py
```

## Docs

- ARCHITECTURE.md - modules, threads, states, collision
- UI_DESIGN.md - screens, colors, fonts, animations
- TASKS.md - build order
