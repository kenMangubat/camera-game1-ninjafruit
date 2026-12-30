# ORCHARD BLADE — Implementation Plan for Gemini 4 Neon (`TASKS.md`)

Read `ARCHITECTURE.md` and `UI_DESIGN.md` before writing code. Execute these **10 small, ordered tasks** sequentially. Do not advance to the next task until the current task's **How to Test** criteria pass.

> **Scaffold Note**: The folder structure from `ARCHITECTURE.md §4` already exists. Every module is a placeholder holding only a docstring (its job and the task that fills it in). `requirements.txt`, `.gitignore` and `README.md` are also in place. Where a task says "Create", fill in the existing placeholder.

> **Platform & Shell Note**: Workspace is `D:\Antigravity\camera-game1-ninjafruit` on Windows with **Python 3.12**. Always run commands through `.venv\Scripts\python.exe`. Do **not** install `opencv-python` (use `opencv-contrib-python` as required by `mediapipe`) and do **not** install legacy `pygame` alongside `pygame-ce`.

---

## Task 1: Environment Bootstrap & 60 FPS Threaded Finger Tracking
**Goal**: Set up the Python 3.12 virtual environment, download `hand_landmarker.task`, and get a 60 FPS AR mirror window tracking up to 2+ index fingertips with glowing blade trails on separate background threads.

### Files Involved
- Create `requirements.txt`
- Create `scripts/setup_assets.py` (downloads `https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task` into `assets/models/hand_landmarker.task` if missing)
- Create `src/__init__.py`, `src/config.py`
- Create `src/vision/__init__.py`, `src/vision/camera_thread.py`, `src/vision/tracker_thread.py`, `src/vision/mapper.py`, `src/vision/finger_tracks.py`
- Edit `main.py` (temporary live-tracking harness rendering the dimmed mirrored webcam feed, Solar Cyan / Electric Orchid blade trails, fingertip cursor ring, and live Render FPS vs. Camera/Tracker FPS readout)

### Implementation Checklist
- Open webcam with `cv2.VideoCapture(0, cv2.CAP_DSHOW)` (fallback `cv2.CAP_ANY`), `640×480` MJPG, horizontal `cv2.flip(frame, 1)`, single-slot `LatestFrameSlot`.
- Run `HandLandmarker` (`RunningMode.VIDEO`, `num_hands=4`) on `HandTrackerThread` with strictly monotonic `timestamp_ms = max(now_ms, last_ms + 1)`.
- Apply identical center-cover crop math (`mapper.py`) to both the webcam background surface and normalized `INDEX_FINGER_TIP` (`landmark[8]`).
- Implement `FingerTrackManager` nearest-neighbor track ID matching and speed-adaptive smoothing ($\alpha \in [0.42, 0.94]$).

### How to Test
1. Create venv & install packages:
   ```powershell
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install --upgrade pip
   .venv\Scripts\python.exe -m pip install -r requirements.txt
   .venv\Scripts\python.exe scripts/setup_assets.py
   ```
2. Verify imports cleanly:
   ```powershell
   .venv\Scripts\python.exe -c "import mediapipe, cv2, pygame, numpy; print('OK', mediapipe.__version__, cv2.__version__, pygame.__version__)"
   ```
3. Launch `main.py` (`.venv\Scripts\python.exe main.py`):
   - Confirm Pygame render FPS stays at **58–60 FPS** even if webcam captures at 30 FPS.
   - Confirm glowing fingertip reticle aligns pixel-for-pixel over your physical index fingertip across all 4 corners.
   - Swipe rapidly side-to-side and bring a second hand into view: confirm zero phantom cross-screen lines when a second hand enters or exits.

---

## Task 2: Continuous Line-Segment Collision Engine (CCD) & Unit Tests
**Goal**: Implement tunnel-proof swept line-segment vs. moving-circle collision math and verify edge cases with automated unit tests before building fruit entities.

### Files Involved
- Create `src/core/__init__.py`, `src/core/collision.py`
- Create `tests/test_collision.py`, `tests/test_mapper_tracks.py`

### Implementation Checklist
- Implement relative-motion segment-circle intersection (`ARCHITECTURE.md §7.1`) returning `(hit: bool, t: float, cut_angle_rad: float, closest_pt: tuple[float, float])`.
- Enforce minimum active slash speed (`v >= 140 px/s`) so motionless fingers do not passively cut objects, while a fast swipe (`A=(100, 360) -> B=(900, 360)` in a single tick) cleanly hits a `R=34` fruit at `(500, 360)`.
- Implement `resolve_swipe_hits(seg_start, seg_end, finger_speed, targets)` sorted ascending by parameter `t ∈ [0.0, 1.0]`.

### How to Test
1. Run automated unit tests:
   ```powershell
   .venv\Scripts\python.exe -m pytest tests/test_collision.py tests/test_mapper_tracks.py -v
   ```
2. Confirm test coverage passes for:
   - Fast `800 px` single-frame swipe passing straight across a small `R=32` circle (`hit == True`).
   - Near-miss swipe `2 px` outside `R + r_blade` (`hit == False`).
   - Moving fruit crossing an opposing swipe in opposite directions (relative-motion catch).
   - Multi-target swipe returning hits ordered strictly by `t` from `A` toward `B`.
   - `mapper.py` 4:3 (`640×480`) to 16:9 (`1280×720`) center alignment `(0.5, 0.5) -> (640, 360)` and 1v1 divider clamping at `x = 640`.

---

## Task 3: Original Fruit Art Baker, Ballistic Entities & Live Slicing Sandbox
**Goal**: Bake all 5 original supersampled fruit illustrations (plus split halves and juice particles) and wire live webcam fast-swipe fruit slicing into the sandbox window.

### Files Involved
- Create `src/ui/__init__.py`, `src/ui/art_baker.py`
- Create `src/core/entities.py`, `src/core/spawner.py`
- Edit `main.py` (spawn fruit waves and allow live webcam finger slicing)

### Implementation Checklist
- Bake `2×` supersampled original sprites (`melon`, `tangelo`, `mango`, `kiwi`, `berry`, and `bomb` visual sprite—bombs non-explosive until Task 8) per `UI_DESIGN.md §4`, with optional `assets/images/<id>.png` override loader.
- Implement `split_fruit_surface(sprite, cut_angle_rad)` generating two `SlicedHalf` entities with outward perpendicular velocity (`±115 px/s`), gravity, and opposing spin (`±260°/s`), plus `14–20` colored `JuiceParticle` droplets and a `0.14s` slash flash line.
- Implement `WaveSpawner` launching ballistic fruit arcs from below `y = 720` into the upper playfield.

### How to Test
1. Run `.venv\Scripts\python.exe main.py` and perform rapid full-arm swipes across rising clusters of 3–4 fruits:
   - Confirm **every** fruit crossed by the swipe line slices reliably without skipping, even during fastest possible hand swipes.
   - Confirm sliced halves separate perpendicular to your actual swipe angle (horizontal slash splits top/bottom; vertical slash splits left/right).
   - Confirm frame rate holds steady at **60 FPS** with 20+ halves and 100+ juice particles active.

---

## Task 4: Procedural WAV Audio Synthesizer & Sound Manager
**Goal**: Generate original `.wav` sound effects and looping background music, and wire low-latency audio playback into fruit slicing.

### Files Involved
- Create `src/audio/__init__.py`, `src/audio/sound_generator.py`, `src/audio/audio_manager.py`
- Edit `scripts/setup_assets.py` (synthesize missing WAVs into `assets/sounds/`)
- Edit `main.py` (initialize `pygame.mixer.pre_init(44100, -16, 2, 512)`, start BGM loop, trigger cut/combo SFX on slice)

### Implementation Checklist
- Synthesize 16-bit 44.1 kHz stereo `.wav` files into `assets/sounds/` only if not already present on disk (`cut_1.wav`, `cut_2.wav`, `cut_3.wav`, `combo.wav`, `bomb_explode.wav`, `hover_tick.wav`, `button_confirm.wav`, `quiz_tick.wav`, `quiz_correct.wav`, `quiz_wrong.wav`, `bgm_loop.wav`).
- Support `AudioManager.play_cut()`, `play_combo()`, `play_explosion()`, `set_bgm_ducked(is_ducked: bool)` (`0.28` normal volume $\leftrightarrow$ `0.12` ducked volume).
- Fail gracefully (silent no-op mode) if the host machine has no audio output device connected.

### How to Test
1. Run `.venv\Scripts\python.exe scripts/setup_assets.py` and verify all 11 `.wav` files exist and are non-empty in `assets/sounds/`.
2. Run `.venv\Scripts\python.exe main.py`:
   - Confirm upbeat background music loops seamlessly without clicks at the loop seam.
   - Slice single fruits and 3-fruit clusters: confirm crisp pitch-varied cut sound on every slice and combo chime on 3+ multi-cuts with zero perceptible audio delay.

---

## Task 5: UI Theme, 1-Second Finger-Dwell Buttons & Main Menu State
**Goal**: Replace the temporary sandbox loop in `main.py` with the modular `GameApp` state machine and hands-free Main Menu (`PLAY`, `1V1`, `EXIT`).

### Files Involved
- Create `src/ui/theme.py`, `src/ui/hover_button.py`
- Create `src/states/__init__.py`, `src/states/base_state.py`, `src/states/menu_state.py`
- Create `src/app.py`
- Edit `main.py` (clean entrypoint instantiating and running `GameApp`)

### Implementation Checklist
- Build `HoverButton` (`UI_DESIGN.md §5.2`): `1.00s` dwell duration, `0.40s` screen-entry warm-up guard, `2.5/s` coyote decay on brief tracking dropout, `+8 px` hover hysteresis, sweeping interior fill bar, and `360°` progress arc around the fingertip reticle.
- Build `MenuState` (`UI_DESIGN.md §6.1`): `"ORCHARD BLADE"` title, camera tracking status pill, ambient drifting background fruits, and safe-zone `PLAY`, `1V1`, and `EXIT` buttons (`x=430, w=420, h=84`).
- Wire `PLAY` momentarily to a stub/sandbox gameplay state and `EXIT` to clean thread + Pygame shutdown.

### How to Test
1. Launch `.venv\Scripts\python.exe main.py`:
   - Verify camera status pill toggles between `"RAISE INDEX FINGER TO START"` (hand hidden) and `"HAND TRACKING ACTIVE"` (hand visible).
   - Hover index finger over `PLAY` for ~`0.5s` then move away: confirm progress bar decays smoothly without triggering.
   - Hold index finger over `EXIT` for `1.0s`: confirm chime plays, window closes cleanly within `< 0.5s`, and Python process exits with code `0` (no hanging background threads).

---

## Task 6: Editable General Knowledge Question Bank & Validator
**Goal**: Author the editable `data/questions.json` file (36+ general-knowledge questions) and implement the validated, non-repeating `QuestionBank` loader.

### Files Involved
- Create `data/questions.json`
- Create `src/data/__init__.py`, `src/data/question_bank.py`
- Create `tests/test_question_bank.py`

### Implementation Checklist
- Populate `data/questions.json` with **36 concise general-knowledge questions** across Science, Geography, History, Nature, Space, and Arts (`question <= 90 chars`, 4 `choices <= 28 chars` each so every item fits both SP and 1v1 half-screen modals cleanly).
- Validate entries on load, skip malformed items with warning logs, deal from a non-repeating shuffle bag, and randomize the 4 choice positions (`A–D`) on each draw while remapping `answer_index`.

### How to Test
1. Run `.venv\Scripts\python.exe -m pytest tests/test_question_bank.py -v`:
   - Confirm all 36 questions in `data/questions.json` pass schema and length checks.
   - Confirm drawing 36 consecutive questions yields 36 unique IDs before reshuffling.
   - Confirm malformed JSON entries or missing file fallbacks never raise unhandled exceptions.
2. Edit one question in `data/questions.json` in a text editor and re-run a quick print check to confirm live custom edits appear immediately on next load.

---

## Task 7: `PlayerArena`, Single-Player (`PLAY`) Progression, HUD & Game Over
**Goal**: Build the self-contained `PlayerArena` simulation, progressive Single-Player difficulty curve, HUD (Score, Best Score, Combo callouts, 3 Orchard Seals), and hands-free Game Over screen.

### Files Involved
- Create `src/core/arena.py`
- Create `src/ui/hud.py`
- Create `src/states/play_sp_state.py`, `src/states/game_over_state.py`
- Edit `src/app.py`, `src/states/menu_state.py` (connect `PLAY` $\rightarrow$ `PlaySPState` $\rightarrow$ `GameOverState`)

### Implementation Checklist
- Encapsulate bounded `viewport_rect` physics, `surface.set_clip(viewport_rect)` rendering, `+10` base score, `3+` swipe combo bonuses (`+10 × (count - 2)`), floating popups, and session `high_score` inside `PlayerArena`.
- Implement the 5-tier progressive difficulty curve (`ARCHITECTURE.md §9.1`).
- Deduct 1 Orchard Seal when an unsliced fruit (never a bomb) falls past `y > 760`; transition to `GameOverState` at `0` seals.
- Build `GameOverState` (`UI_DESIGN.md §6.5`) with count-up score animation, defeat reason subtitle, stats row, and `1.0s` finger-dwell `PLAY AGAIN` and `MAIN MENU` buttons.

### How to Test
1. Launch `.venv\Scripts\python.exe main.py`, dwell `1.0s` on `PLAY`:
   - Slice fruits for 45+ seconds: confirm wave cadence, fruit count, and fall speed ramp up noticeably across Tiers 1–3.
   - Slice 3+ fruits in one fast swipe: confirm `"3x COMBO! +10"` floating gold badge and bonus points.
   - Let 3 fruits drop unsliced: confirm seals crack one-by-one, `GameOverState` opens, and holding finger `1.0s` on `PLAY AGAIN` or `MAIN MENU` navigates hands-free.

---

## Task 8: Bomb Twist & 10-Second Question Popup Modal
**Goal**: Enable sparking Enigma Bombs and the `QuizOverlay` multiple-choice defusal popup in `PlayerArena` (supporting both full-screen SP layout and `640 px` half-screen 1v1 layout).

### Files Involved
- Create `src/ui/quiz_overlay.py`
- Edit `src/core/arena.py`, `src/states/play_sp_state.py`

### Implementation Checklist
- Render Enigma Bombs with live fuse sparks, pulsing crimson danger ring, and golden `?` emblem (`UI_DESIGN.md §4`).
- On bomb hit in `resolve_swipe_hits`:
  1. Play `bomb_explode.wav`, trigger `0.35s` viewport-scoped screen shake, duck BGM volume to `0.12`.
  2. Transition arena to `QUIZ_PAUSED` (freezing existing fruits/particles in place) and instantiate `QuizOverlay(mode="full" | "half")` with a fresh question from `QuestionBank`.
  3. After `0.40s` pop-in guard, run `10.0s` countdown (`quiz_tick.wav` at `3, 2, 1s`) and accept `1.0s` finger-dwell over Choices `A–D`.
- **Correct Answer**: Play `quiz_correct.wav`, restore BGM volume, remove sliced bomb, reset `track.prev_slice_pos = track.smooth_pos`, grant `0.75s` post-quiz bomb immunity, and resume after `0.45s` `"DEFUSED!"` pulse.
- **Wrong Answer or `10.0s` Timeout**: Play `quiz_wrong.wav`, highlight correct choice for `0.90s`, transition arena to `ELIMINATED` $\rightarrow$ `GameOverState` (with reason `"BOMB DETONATED — WRONG ANSWER"` or `"BOMB TIMER EXPIRED"`).

### How to Test
1. Launch `PLAY` and intentionally slice an Enigma Bomb:
   - Confirm explosion sound plays, gameplay freezes immediately, and the 4-choice question modal appears with a 10s depleting bar.
   - Hold finger `1.0s` over the **correct** choice: confirm game resumes smoothly and your resting finger does not immediately explode another nearby bomb (`0.75s` shield).
2. Slice a second bomb and hold finger over a **wrong** choice: confirm `GAME OVER`.
3. Replay, slice a bomb, and wait `10.0s` without answering: confirm `GAME OVER` triggers automatically at `00.0s`.

---

## Task 9: 1v1 Split-Screen Mode & Winner / Tie Screen
**Goal**: Build the 60-second dual-player split-screen mode (`1V1`) on one webcam with independent per-side bomb pauses, per-side elimination, and the Winner / Tie celebration screen.

### Files Involved
- Create `src/states/play_1v1_state.py`, `src/states/match_result_state.py`
- Edit `src/vision/finger_tracks.py` (verify `get_1v1_tracks(split_x=640)` locks max 1 hand in `x < 640` to P1 and max 1 hand in `x >= 640` to P2, clamping slice segments to each half)
- Edit `src/ui/hud.py`, `src/app.py`, `src/states/menu_state.py`

### Implementation Checklist
- Instantiate `left_arena` (`Rect(0, 0, 640, 720)`, Solar Cyan `#22D3EE`) and `right_arena` (`Rect(640, 0, 640, 720)`, Electric Orchid `#E879F9`) fed by a shared `MatchWaveSeed` (`ARCHITECTURE.md §9.1`) and preceded by a `"3 - 2 - 1 - SLICE!"` start banner.
- Run global `60.0s` match countdown in the top-center clock pill (`UI_DESIGN.md §6.4`) and display the live leader crown `👑`.
- Verify complete side isolation:
  - When P1 slices a bomb, `QuizOverlay(mode="half")` pauses **only** `left_arena` (`x=0..640`); `right_arena` (`x=640..1280`) and the `60s` match clock keep running at 60 FPS (BGM ducks only while at least one side is in `QUIZ_PAUSED`).
  - If P1 fails a question or times out (`10s`), `left_arena` enters `ELIMINATED` (*"KNOCKED OUT! SCORE LOCKED"*) while P2 keeps slicing until `00:00` (if *both* P1 and P2 reach `ELIMINATED` early, end match after `1.0s`).
- Build `MatchResultState` (`UI_DESIGN.md §6.6`): `"PLAYER 1 WINS!"`, `"PLAYER 2 WINS!"`, or `"IT'S A TIE!"` when `p1.score == p2.score`, confetti burst, side-by-side stat cards, and `1.0s` dwell `REMATCH` / `MAIN MENU` buttons.

### How to Test
1. Stand with two hands (or two players) in front of the webcam—left hand in left half, right hand in right half—and select `1V1`:
   - Confirm Solar Cyan blade tracks left half only (`x < 640`) and Electric Orchid blade tracks right half only (`x >= 640`), and swiping across the middle cannot cut the opponent's fruit.
2. Slice a bomb on the **Left** side while continuing to wave/slice on the **Right** side:
   - Confirm Left side freezes and shows the half-screen Question Popup while Right side keeps spawning and slicing fruit at **60 FPS**!
3. Intentionally fail the Left side's question:
   - Confirm Left side locks with `"KNOCKED OUT!"` while Right side continues playing until the 60s timer ends, transitioning to the Winner screen.
4. Test tie logic (e.g., let clock expire at `0 - 0` or equal scores, plus add a unit check): confirm `"IT'S A TIE!"` renders cleanly when scores match.

---

## Task 10: Performance Stress Test, Resilience & Final Polish
**Goal**: Audit 60 FPS frame pacing, camera-unplug resilience, audio balance, and full feature compliance.

### Files Involved
- Review & polish `src/vision/camera_thread.py`, `src/app.py`, `src/ui/hud.py`, `tests/*`

### Implementation Checklist
- Confirm `cached_ar_backdrop` only converts the webcam RGB array to a Pygame `Surface` when `LatestFrameSlot.seq_id` actually increments (avoiding redundant `60 Hz` surface conversions on `30 Hz` cameras).
- Cap active `JuiceParticle` count per arena (`MAX_PARTICLES = 140`, oldest recycled first) to guarantee 60 FPS during massive combos.
- Test camera-missing/unplugged fallback banner (*"Webcam Not Detected — Reconnecting..."*) so launching without a webcam never crashes with a `NoneType` frame error.
- Add keyboard `F11` scaled-fullscreen toggle and `F3` optional debug FPS/latency overlay (off by default).

### How to Test
1. Run full automated test suite:
   ```powershell
   .venv\Scripts\python.exe -m pytest -v
   ```
2. Toggle `F3` debug overlay during an intense 1v1 match with one side in a Bomb Question and the other slicing a 4-fruit combo: confirm main-loop frame time stays `< 16.6 ms` (**60 FPS**).
3. Walk through every requirement end-to-end hands-free: Menu (`PLAY` $\rightarrow$ slice $\rightarrow$ bomb $\rightarrow$ correct answer $\rightarrow$ bomb $\rightarrow$ wrong answer $\rightarrow$ Game Over $\rightarrow$ `MAIN MENU` $\rightarrow$ `1V1` $\rightarrow$ per-side bomb $\rightarrow$ per-side KO $\rightarrow$ 60s end / Winner / Tie $\rightarrow$ `MAIN MENU` $\rightarrow$ `EXIT`).
