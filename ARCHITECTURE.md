# ORCHARD BLADE — System Architecture (`ARCHITECTURE.md`)

## 1. Overview & Architectural Goals

**Orchard Blade** is a hands-free, webcam-controlled arcade fruit-slicing and trivia game built for **60 FPS** responsiveness on Windows. Players use their physical index finger in front of a single webcam as a glowing blade—no mouse or touch input is used during menus, gameplay, or trivia prompts.

### Core Engineering Priorities
1. **Decoupled 60 FPS Main Loop**: The Pygame game loop runs strictly at 60 FPS (`dt` clamped to `<= 0.05s`) and never blocks on USB webcam I/O or neural hand-landmark inference.
2. **Vision pipeline**. The camera and MediaPipe run on dedicated threads. Inference takes the latest camera frame. The renderer processes up to eight recent landmark readings together to preserve fast changes of direction.
3. **Tunnel-Proof Fast Swipes**: Slicing uses **2D relative-motion continuous collision detection (CCD)** along the full line segment between consecutive index-fingertip positions, ensuring rapid full-screen hand swipes never skip fruit between camera frames.
4. **Unified Arena Abstraction**: Both Single-Player (`PLAY`, one `1280×720` arena) and Split-Screen (`1V1`, two independent `640×720` arenas) reuse the exact same `PlayerArena` simulation class so a bomb sliced by one 1v1 player pauses only their half of the screen while the opponent continues uninterrupted.
5. **Self-Contained Original Assets**: Original vector-styled fruit/bomb sprites and synthesized `.wav` sound effects/music are deterministically generated via code (with drop-in PNG/WAV file override support) so the repository runs out-of-the-box with zero copyrighted assets or broken external links.

---

## 2. Design Assumptions & Existing Workspace Audit

### Existing Workspace Inspection
- Inspected `D:\Antigravity\camera-game1-ninjafruit`: contains only an empty `main.py` (`0 bytes`). No legacy code or assets exist yet; `main.py` is preserved as the top-level application entrypoint.
- Verified host Python interpreter: **Python 3.12.10** (`win_amd64`).

### Explicit Design Assumptions
1. **Original Title & Theme**: The game is titled **Orchard Blade** with a *"Twilight Botanical Arcade"* aesthetic—a dimmed, horizontally mirrored live webcam AR backdrop overlaid with vibrant original botanical fruit illustrations and luminous blade trails.
2. **Logical Resolution & Fullscreen**: Fixed `1280 × 720` (16:9 HD) logical coordinate canvas launching **fullscreen by default** via `pygame.SCALED | pygame.FULLSCREEN`. At any time (including mid-match), players can press `F11` or `Alt+Enter` to toggle Windowed mode (with standard Windows `_` minimize button) or `F10` / `Alt+Tab` / `Win+D` to minimize directly to the taskbar. Minimizing automatically pauses active gameplay updates and BGM until restored; `ESC` returns to menu / quits cleanly, while 100% of game flows (`PLAY`, `1V1`, `EXIT`, `PLAY AGAIN`, `MAIN MENU`) remain hands-free via 1-second finger-dwell buttons.
3. **Single-Player (`PLAY`) Failure Conditions**: Players start with **3 Orchard Seals (Lives)**. Missing an unsliced fruit that falls back off the bottom edge costs 1 life (unsliced bombs falling off-screen do *not* cost a life). Losing all 3 lives **or** failing a 10-second Bomb Question (wrong choice or timeout) triggers `GAME OVER`.
4. **1v1 (`1V1`) Rules & Fairness**:
   - Matches run on a **60-second global countdown**, and **each player also starts with 3 Lives** (`-1` life whenever an unsliced fruit falls off that player's half). Losing all 3 lives **or** failing a Bomb Question ends that player's run (`ELIMINATED` / `KNOCKED OUT`), locking their score and stopping their side while the opponent plays out the remaining clock.
   - If *both* players are eliminated before `00:00`, the match concludes immediately (after a `1.0s` dramatic pause) rather than idling until timer expiry.
   - If `00:00` expires while one player has an unanswered Bomb Question open, the match ends immediately on current earned scores without penalty.
   - Both lanes draw from an identical seeded wave cadence so P1 and P2 receive equal scoring opportunities.
5. **Post-Quiz Bomb Grace**: Answering a Bomb Question correctly defuses the sliced bomb, resets the finger blade's `prev_pos = curr_pos`, and grants `0.75s` immunity against other airborne bombs on that player's side so a resting finger over an answer button never triggers an unavoidable chain-explosion on the unpause frame.

---

## 3. Technology Stack & Verified Version Compatibility

All package versions below have precompiled `cp312-win_amd64` wheels verified to coexist without binary or namespace conflicts on **Python 3.12 (Windows x64)**.

| Component | Package (`requirements.txt`) | Version Constraint | Architectural Rationale & Compatibility Notes |
| :--- | :--- | :--- | :--- |
| **Runtime** | Python | `3.12.x` (`3.12.10`) | Installed on host; create isolated `.venv` in project root. |
| **Hand Tracking** | `mediapipe` | `>=0.10.30,<0.11.0` (target `0.10.32`) | Ships native Python 3.12 Windows wheels. **Critical:** `mp.solutions.hands` was removed in `0.10.30+`; use `mediapipe.tasks.python.vision.HandLandmarker` exclusively with `hand_landmarker.task`. |
| **Camera / Vision** | `opencv-contrib-python` | `>=4.9.0,<4.12.0` | **Do NOT add `opencv-python` alongside `mediapipe`.** `mediapipe` explicitly depends on `opencv-contrib-python`; installing both creates duplicate `cv2/` files in `site-packages`. Provides identical `import cv2`. |
| **Game Engine / UI** | `pygame-ce` | `>=2.5.2,<2.6.0` | Drop-in `import pygame` Community Edition with modern SDL2, Python 3.12 wheels, SIMD alpha-blitting for 60 FPS AR overlays, and `pygame.FRect`. **Do NOT install legacy `pygame` in the same venv.** |
| **Math & Audio Synth** | `numpy` | `>=1.26.4,<2.3.0` | Vectorized geometry, `pygame.surfarray` webcam frame conversion, and procedural 16-bit PCM `.wav` audio synthesis. |
| **Windows C++ Runtime** | `msvc-runtime` | `>=14.40.0` | Safeguards Windows systems missing VC++ Redistributable DLLs when loading `mediapipe` `_framework_bindings`. |
| **Testing** | `pytest` | `>=8.2.0,<9.0.0` | Automated unit verification for CCD math, coordinate mapping, hand tracking association, and JSON question loading. |

### Recommended `requirements.txt`
```text
mediapipe>=0.10.30,<0.11.0
opencv-contrib-python>=4.9.0,<4.12.0
pygame-ce>=2.5.2,<2.6.0
numpy>=1.26.4,<2.3.0
msvc-runtime>=14.40.0
pytest>=8.2.0,<9.0.0
```

---

## 4. Folder Structure & Module Responsibilities

```text
camera-game1-ninjafruit/
├── main.py                        # Entrypoint: initializes assets/logging and runs GameApp
├── requirements.txt               # Verified Python 3.12 dependency pins
├── ARCHITECTURE.md                # System architecture specification
├── UI_DESIGN.md                   # Visual design, layout, HUD & animation specification
├── TASKS.md                       # Incremental build & verification plan for Gemini 4 Neon
├── assets/
│   ├── models/
│   │   └── hand_landmarker.task   # Official MediaPipe float16 HandLandmarker model (~7.8 MB)
│   ├── fonts/                     # Optional custom .ttf fonts (falls back to Windows Segoe UI/ Bahnschrift)
│   ├── images/                    # Optional custom PNG overrides; procedural sprites baked in memory
│   └── sounds/                    # Auto-synthesized (or user-replaced CC0) WAV SFX & BGM files
├── data/
│   └── questions.json             # Editable UTF-8 general-knowledge question bank (35+ starter items)
├── scripts/
│   └── setup_assets.py            # Bootstrap utility: fetches hand_landmarker.task & synthesizes missing WAVs
├── src/
│   ├── __init__.py
│   ├── config.py                  # Immutable tuning constants (dimensions, physics, dwell, difficulty, audio)
│   ├── app.py                     # GameApp: owns Pygame display/clock, vision pipeline, audio, active State
│   ├── vision/
│   │   ├── __init__.py
│   │   ├── camera_thread.py       # Thread 1: DirectShow webcam capture, horizontal flip, RGB conversion
│   │   ├── tracker_thread.py      # Thread 2: MediaPipe HandLandmarker (RunningMode.VIDEO) inference worker
│   │   ├── mapper.py              # Cover-crop transform aligning camera frames & normalized landmarks to 1280x720
│   │   └── finger_tracks.py       # Persistent finger track matching, speed-adaptive smoothing, 1v1 lane assignment
│   ├── core/
│   │   ├── __init__.py
│   │   ├── collision.py           # Analytic swept line-segment vs moving-circle CCD & cut-angle calculation
│   │   ├── entities.py            # Fruit, SlicedHalf, Bomb, JuiceParticle, BladeSpark, FloatingPopup dataclasses
│   │   ├── spawner.py             # Wave scheduler, SP difficulty curve, deterministic seeded 1v1 generator
│   │   └── arena.py               # PlayerArena: independent bounded simulation (physics, cuts, combos, quiz state)
│   ├── data/
│   │   ├── __init__.py
│   │   └── question_bank.py       # JSON schema loader, validator, non-repeating shuffle bag, choice randomizer
│   ├── audio/
│   │   ├── __init__.py
│   │   ├── sound_generator.py     # NumPy + stdlib wave procedural generator for cuts, bomb, UI & BGM loop
│   │   └── audio_manager.py       # Channel mixer, pitch-varied slice playback, BGM volume ducking during quizzes
│   ├── ui/
│   │   ├── __init__.py
│   │   ├── theme.py               # Color tokens, font cache, rounded glass panels, text outlines, AR backdrop tint
│   │   ├── art_baker.py           # 2x supersampled original fruit & bomb sprites + rotated sliced-half generator
│   │   ├── hover_button.py        # 1.0s finger-dwell button widget with coyote decay & progress ring
│   │   ├── hud.py                 # SP & 1v1 scoreboards, Orchard Seal lives, 60s match clock, blade cursor/trail
│   │   └── quiz_overlay.py        # Bomb Question modal controller/renderer (full-screen SP & 640px half-screen 1v1)
│   └── states/
│       ├── __init__.py
│       ├── base_state.py          # Abstract BaseState (on_enter, on_exit, update, render)
│       ├── menu_state.py          # Main menu (PLAY, 1V1, EXIT hover buttons + camera tracking readiness indicator)
│       ├── play_sp_state.py       # Single-player gameplay orchestrating 1 full-screen PlayerArena
│       ├── play_1v1_state.py      # Split-screen gameplay orchestrating 2 half-screen PlayerArenas & 60s match clock
│       ├── game_over_state.py     # SP Game Over screen (score, best score, cause of defeat, PLAY AGAIN / MENU)
│       └── match_result_state.py  # 1v1 Winner / Tie celebration screen (P1 vs P2 stats, REMATCH / MENU)
└── tests/
    ├── test_collision.py          # Fast-swipe tunneling, glancing hits, stationary-finger & multi-hit t-ordering tests
    ├── test_question_bank.py      # Valid load, malformed entry skip, non-repeating bag cycle & choice shuffle tests
    └── test_mapper_tracks.py      # 4:3-to-16:9 cover crop math, hand swap immunity & 1v1 center-divider clamp tests
```

---

## 5. Threading Model & Vision Pipeline

Orchard Blade uses three threads and bounded buffers so camera capture and inference can proceed independently of the Pygame render loop.

```mermaid
flowchart LR
    subgraph T1["Thread 1: CameraCaptureThread (Daemon)"]
        CAM["OpenCV VideoCapture\n640x480 MJPG (CAP_DSHOW)"] --> FLIP["cv2.flip(frame, 1)\n+ BGR to RGB"]
    end

    FLIP -->|"Atomic overwrite\nLatestFrameSlot (seq_id)"| SLOT1[("LatestFrameSlot\nrgb_frame, seq_id, ts_ns")]

    subgraph T2["Thread 2: HandTrackerThread (Daemon)"]
        WAIT["Wait for seq_id > last_seq"] --> MP["HandLandmarker.detect_for_video\nRunningMode.VIDEO, num_hands=4"]
    end

    SLOT1 -->|"Read newest frame\n(drops stale frames)"| WAIT
    MP -->|"Recent readings"| SLOT2[("LatestLandmarksSlot\nfingertips_norm, det_seq, ts_ns")]

    subgraph T0["Main Thread: Pygame GameApp (Locked 60 FPS)"]
        POLL["Poll LatestFrameSlot &\nLatestLandmarksSlot"] --> TRACK["FingerTrackManager\nMatch IDs + Adaptive Smooth"]
        TRACK --> SIM["Active GameState / PlayerArena\nPhysics + Swept CCD + Dwell UI"]
        SIM --> RENDER["Render AR Camera Backdrop\n+ Entities + Blade Trails + HUD"]
    end

    SLOT1 -->|"Convert to Surface\nonly when seq_id changes"| POLL
    SLOT2 --> POLL
```

### Critical Threading & Windows Webcam Rules
1. **Low-Latency Windows Capture (`camera_thread.py`)**:
   - Open webcam with `cv2.VideoCapture(index, cv2.CAP_DSHOW)` on Windows (falling back to `cv2.CAP_ANY` if DirectShow fails). DirectShow avoids Windows MSMF's 4–8 second startup stall.
   - Request `CAP_PROP_FOURCC = VideoWriter_fourcc(*"MJPG")`, `CAP_PROP_FRAME_WIDTH = 640`, `CAP_PROP_FRAME_HEIGHT = 480`, `CAP_PROP_FPS = 60` (accepting 30 FPS gracefully if hardware-limited), and `CAP_PROP_BUFFERSIZE = 1`.
   - Mirror immediately via `cv2.flip(bgr, 1)` and convert to contiguous `RGB` (`np.ascontiguousarray`) once on Thread 1 so both MediaPipe and Pygame consume ready-to-use mirrored RGB arrays.
2. **Why `RunningMode.VIDEO` on a Dedicated Python Thread (`tracker_thread.py`)**:
   - `RunningMode.VIDEO` enables MediaPipe's temporal palm-tracking optimization (reusing prior-frame hand crops instead of full-frame palm detection every frame, cutting CPU inference time by ~50% compared to `IMAGE` mode) while avoiding Python GIL shutdown deadlocks occasionally seen in `LIVE_STREAM` C++ callbacks on Windows.
   - **Monotonic Timestamp Contract**: `detect_for_video(mp_image, timestamp_ms)` raises a C++ `ValueError` if two calls ever pass equal or decreasing timestamps. Enforce:
     ```python
     now_ms = time.perf_counter_ns() // 1_000_000
     timestamp_ms = max(now_ms, self._last_timestamp_ms + 1)
     self._last_timestamp_ms = timestamp_ms
     ```
   - Configure `num_hands = 4`, `min_hand_detection_confidence = 0.55`, `min_hand_presence_confidence = 0.55`, `min_tracking_confidence = 0.50`. Using `num_hands = 4` incurs zero extra cost when only 1–2 hands are visible, while preventing one 1v1 player who accidentally raises *both* hands from starving the other player's hand detection slot.
3. **Thread-Safe Synchronization & Clean Shutdown**:
   - `LatestFrameSlot` uses a condition variable to wake the tracker when a new frame arrives. `LatestLandmarksSlot` retains up to eight snapshots. The game processes unseen positions from the most recent 120 ms in sequence during one render tick.
   - On exit (`ESC` or `EXIT` button), `GameApp` sets `stop_event.set()`, wakes `new_frame_event.set()`, joins both worker threads with a `1.5s` timeout, closes `HandLandmarker`, releases `cv2.VideoCapture`, and calls `pygame.quit()`.
4. **Camera-Missing / Disconnected Resilience**:
   - If no webcam is detected (or frames stop arriving for `> 1.5s`), `CameraCaptureThread` sets `camera_status = DISCONNECTED` and retries every `2.0s`. The UI displays a clear non-crashing banner (*"Webcam Not Detected — Check Camera Connection"*) and auto-pauses active arenas until frames resume.

---

## 6. Coordinate Mapping, Finger Identity & Adaptive Smoothing

### 6.1 Cover-Crop Camera-to-Screen Alignment (`mapper.py`)
Webcams typically output `640×480` (4:3) while the game renders at `1280×720` (16:9). Stretching 4:3 to 16:9 distorts hand proportions; mismatching background crop vs. landmark math offsets the blade from the player's visible finger.

Both the webcam AR background surface and MediaPipe normalized coordinates $(u, v) \in [0, 1]^2$ (from Landmark `8`, `INDEX_FINGER_TIP`, on the already-mirrored image) MUST share the exact same **center-cover transform**:

$$s = \max\left(\frac{W_{\text{screen}}}{W_{\text{cam}}},\ \frac{H_{\text{screen}}}{H_{\text{cam}}}\right)$$

$$\text{crop}_x = \frac{W_{\text{cam}} \cdot s - W_{\text{screen}}}{2}, \qquad \text{crop}_y = \frac{H_{\text{cam}} \cdot s - H_{\text{screen}}}{2}$$

$$x_{\text{screen}} = u \cdot (W_{\text{cam}} \cdot s) - \text{crop}_x, \qquad y_{\text{screen}} = v \cdot (H_{\text{cam}} \cdot s) - \text{crop}_y$$

For `640×480` → `1280×720`: $s = 2.0$, $\text{crop}_x = 0$, $\text{crop}_y = 120$. Every landmark overlays pixel-for-pixel onto the player's physical fingertip on the AR background.

### 6.2 Nearest-Neighbor Track Association (`finger_tracks.py`)
MediaPipe does **not** guarantee stable list ordering in `result.hand_landmarks` across frames when multiple hands are present. Connecting `hand[0]_{t-1}` to `hand[0]_t` naively causes full-screen phantom slices if hand indices swap.

`FingerTrackManager` maintains persistent `FingerTrack` objects (`track_id`, `raw_pos`, `smooth_pos`, `prev_slice_pos`, `speed_px_s`, `last_seen_s`, `trail: deque`):
1. **Greedy Distance Matching**: On each new `det_seq`, compute pairwise Euclidean distances between active tracks and newly detected index fingertips (`landmark[8]`). Match closest pairs up to `MAX_MATCH_DIST = 480 px` (scaled up proportionally if `dt_det > 0.04s`).
2. **Track Lifecycle**:
   - Unmatched new detections spawn a fresh `FingerTrack` with `prev_slice_pos = smooth_pos` (zero-length initial segment—**no phantom entry slice**).
   - Unmatched tracks expire after 140 ms. Fast single-hand swipes retain their cursor for up to 220 ms. Only real measurements advance dwell controls.
   - During calibration, `index_pose.py` learns the extended-index centroid from reliable 3D joints or a clear image projection. The seed poses and angle checks come from AI Finger Counter.
   - On single-hand detection gaps, `swipe_recovery.py` searches for the previous fingertip outline in the current frame. The renderer can use this location or bounded velocity prediction. The collision engine waits for a real endpoint within 120 ms and checks motion consistency before joining the segment. Capture timestamps determine speed, and render timestamps govern cursor expiry.
   - In single-hand mode, `hand_follow.py` estimates how far the hand jumped on a thumbnail and shifts the frame by that amount before inference, so MediaPipe's prior-frame crop still contains the hand. After a miss it searches a close-up on the same frame. Landmarks are converted back to frame coordinates.
   - `FingerTrack.trail_segments()` returns the visible blade, including its predicted part. The arena cuts any fruit it overlaps. Bombs respond only to measured swipe segments.
3. **Speed-Adaptive Smoothing (Zero-Lag Swipes + Steady Button Hovering)**:
   - Compute instantaneous raw speed $v = \|\mathbf{p}_{\text{raw}} - \mathbf{p}_{\text{smooth}}\| / \Delta t$.
   - Blend smoothing factor $\alpha \in [0.42, 0.94]$ linearly as $v$ rises from `120 px/s` (steady hover: damps webcam micro-jitter on buttons) to `900 px/s` (fast slash: near-raw responsiveness):
     $$\alpha = \text{clamp}\left(0.42 + 0.52 \cdot \frac{v - 120}{780},\ 0.42,\ 0.94\right)$$
     $$\mathbf{p}_{\text{smooth}} \leftarrow \mathbf{p}_{\text{smooth}} + \alpha (\mathbf{p}_{\text{raw}} - \mathbf{p}_{\text{smooth}})$$
4. **1v1 Zone Partitioning ("One Hand Per Player")**:
   - **Single-Player / Global Menus**: Select the primary active `FingerTrack` (sticking to the current `primary_track_id` while alive so an accidental bystander hand does not hijack cursor control).
   - **1v1 Mode**:
     - Left Half (`x < 640`) assigns at most **one** locked `FingerTrack` to **Player 1**.
     - Right Half (`x >= 640`) assigns at most **one** locked `FingerTrack` to **Player 2**.
     - Slice segments for Player 1 are clamped to `x <= 638` and Player 2 to `x >= 642`, preventing cross-border griefing across the center split line.

---

## 7. Continuous Collision Detection (CCD) Method (`collision.py`)

Fast hand swipes can easily travel `250–500 px` between two 30 FPS camera frames, jumping completely over a `72 px` fruit if only point-in-circle tests are used.

### 7.1 Relative-Motion Swept Segment vs. Circle Test
Let a finger track move from $\mathbf{A} = (x_1, y_1)$ (`prev_slice_pos`) to $\mathbf{B} = (x_2, y_2)$ (`curr_smooth_pos`) during an update step, while a target entity (fruit or bomb) moves from $\mathbf{C}_{\text{prev}}$ to $\mathbf{C}_{\text{curr}}$ with hit radius $R$ and blade radius $r_{\text{blade}} = 6\text{ px}$.

1. **Minimum Active Slash Gate**:
   Compute segment length $L = \|\mathbf{B} - \mathbf{A}\|$ and track speed $v$. To prevent stationary resting fingers from passively cutting objects on unpause, require $v \ge 140\text{ px/s}$ (roughly `2.3 px` per 60 FPS frame—imperceptible during any intentional motion).
2. **Transform into Target's Rest Frame**:
   Account for simultaneous fruit motion and finger motion over the step by shifting segment start $\mathbf{A}$ into the entity's frame of reference:
   $$\mathbf{A}_{\text{rel}} = \mathbf{A} + (\mathbf{C}_{\text{curr}} - \mathbf{C}_{\text{prev}}), \qquad \mathbf{d} = \mathbf{B} - \mathbf{A}_{\text{rel}}$$
3. **Closest Point on Segment $\mathbf{A}_{\text{rel}}\mathbf{B}$ to $\mathbf{C}_{\text{curr}}$**:
   Let $L_{\text{rel}}^2 = \mathbf{d} \cdot \mathbf{d}$ and $R_{\text{eff}} = R + r_{\text{blade}}$.
   - If $L_{\text{rel}}^2 < 10^{-6}$: closest point is $\mathbf{Q} = \mathbf{B}$, parameter $t = 1.0$.
   - Otherwise:
     $$t = \text{clamp}\left(\frac{(\mathbf{C}_{\text{curr}} - \mathbf{A}_{\text{rel}}) \cdot \mathbf{d}}{L_{\text{rel}}^2},\ 0.0,\ 1.0\right), \qquad \mathbf{Q} = \mathbf{A}_{\text{rel}} + t\,\mathbf{d}$$
4. **Intersection Criterion & Cut Angle**:
   - Hit occurs iff $\|\mathbf{C}_{\text{curr}} - \mathbf{Q}\|^2 \le R_{\text{eff}}^2$.
   - Slice angle $\theta = \operatorname{atan2}(B_y - A_y,\ B_x - A_x)$ determines the split plane of the two `SlicedHalf` sprites and directional velocity of juice particles.
5. **Time-Ordered Multi-Hit Resolution Along One Swipe**:
   - Collect all unsliced entities intersected by segment $\mathbf{A}\mathbf{B}$ and sort ascending by normalized impact parameter $t \in [0, 1]$.
   - Process hits in $t$-order: fruits hit *before* a bomb along the swipe path ($t_{\text{fruit}} < t_{\text{bomb}}$) award points first; the moment a bomb hit is processed, the arena transitions immediately to `QUIZ_PAUSED` and stops resolving later hits on that swipe.
6. **Sub-Frame Advance Rule**:
   - Update `track.prev_slice_pos = track.smooth_pos` every 60 FPS tick after collision resolution (and reset `prev_slice_pos = smooth_pos` whenever an arena transitions into or out of `QUIZ_PAUSED`).

---

## 8. Game States & Arena Lifecycle

### 8.1 Top-Level Application State Machine (`src/states/`)

```mermaid
stateDiagram-v2
    [*] --> MenuState
    MenuState --> PlaySPState : Hold "PLAY" (1.0s)
    MenuState --> Play1v1State : Hold "1V1" (1.0s)
    MenuState --> [*] : Hold "EXIT" (1.0s) / ESC

    PlaySPState --> GameOverState : Lives == 0 OR Quiz Failed/Timeout
    GameOverState --> PlaySPState : Hold "PLAY AGAIN" (1.0s)
    GameOverState --> MenuState : Hold "MAIN MENU" (1.0s)

    Play1v1State --> MatchResultState : 60s Match Timer == 0 OR Both Sides Eliminated
    MatchResultState --> Play1v1State : Hold "REMATCH" (1.0s)
    MatchResultState --> MenuState : Hold "MAIN MENU" (1.0s)
```

### 8.2 Internal `PlayerArena` Sub-State Machine (`src/core/arena.py`)
Each `PlayerArena` encapsulates its own `viewport_rect`, `entities`, `particles`, `score`, `combo_tracker`, `spawner`, and `quiz_session`.
- `PlaySPState` owns **1** `PlayerArena` (`Rect(0, 0, 1280, 720)`).
- `Play1v1State` owns **2** `PlayerArena` instances (`left_arena` at `Rect(0, 0, 640, 720)` and `right_arena` at `Rect(640, 0, 640, 720)`).

| Arena Sub-State | Physics & Spawner | Finger Input Routing | Transitions |
| :--- | :--- | :--- | :--- |
| `RUNNING` | Active at 60 FPS; difficulty/waves advance; `bomb_grace_timer` ticks down. | Routed to Swept CCD slicer against active fruits & bombs (bombs ignored while `bomb_grace_timer > 0`). |- Slice Bomb $\rightarrow$ play `bomb_explode`, draw question from `QuestionBank`, enter `QUIZ_PAUSED`.<br>- (SP only) `lives == 0` $\rightarrow$ `ELIMINATED`. |
| `QUIZ_PAUSED` | **Frozen in place** for *this* arena only (fruits & particles render dimmed underneath modal). | Routed exclusively to `QuizOverlay` 4 choice `HoverButton`s (`1.0s` dwell) after `0.40s` modal entrance warm-up. `10.0s` quiz timer ticks down. | - Correct choice held `1.0s` $\rightarrow$ play `quiz_correct`, remove sliced bomb, set `bomb_grace_timer = 0.75s`, enter `RESUMING` (`0.45s` beat) $\rightarrow$ `RUNNING`.<br>- Wrong choice held `1.0s` OR `quiz_timer <= 0` $\rightarrow$ play `quiz_wrong`, enter `FAILED_FEEDBACK` (`0.90s` reveal) $\rightarrow$ `ELIMINATED`. |
| `RESUMING` | Brief `0.45s` *"DEFUSED!"* countdown pulse; resets `track.prev_slice_pos = track.smooth_pos`. | Slicing suppressed during `0.45s` beat. | Timer expires $\rightarrow$ `RUNNING`. |
| `ELIMINATED` | Spawner halted; remaining fruits fall away. | Disabled for this arena. | - In `PlaySPState`: transitions immediately to `GameOverState`.<br>- In `Play1v1State`: locks player's score and displays *"KNOCKED OUT — SCORE LOCKED"* banner while opponent's arena keeps running until `match_timer <= 0` (or both eliminated). |

---

## 9. Gameplay Mechanics, Data Schemas & Audio Pipeline

### 9.1 Progressive Difficulty Curve (`spawner.py`)
- **Ballistics**: Entities launch upward from randomized `x` positions within `[viewport.left + 70, viewport.right - 70]` at `y = viewport.bottom + 50`, aimed toward an apex band `[viewport.top + 110, viewport.top + 300]` under downward gravity $g = 980 \cdot s_g\text{ px/s}^2$, with angular spin $\omega \in [-220^\circ/\text{s}, +220^\circ/\text{s}]$.
- **Single-Player Scaling** (keyed by arena `active_elapsed_s`, which pauses during `QUIZ_PAUSED`):
  - **Wave Interval**: $\max(0.85,\ 1.85 - 0.011 \cdot t_{\text{active}})$ seconds.
  - **Fruits per Wave**: scales from `1–2` (`0–15s`) $\rightarrow$ `2–3` (`15–35s`) $\rightarrow$ `2–4` (`35–60s`) $\rightarrow$ `3–5` (`60–90s`) $\rightarrow$ `4–6` (`90s+`).
  - **Bomb Spawn Probability** (per wave): scales from `15%` (`0–15s`) up to `40%` cap (`75s+`), max `1` bomb per wave below `45s` and max `2` bombs per wave thereafter.
  - **Gravity / Speed Multiplier $s_g$**: scales smoothly from `1.00` to `1.32` over `90s` (with initial upward velocity scaled by $\sqrt{s_g}$ so apex heights remain reachable while flight time tightens).
- **1v1 Fair Wave Schedule**:
  - Each lane starts with two single-fruit waves without bombs. Later waves launch one or two fruit, with a 20% chance per wave of launching one fruit followed by a bomb instead. Waves start 2.70 seconds apart and gradually approach 2.40 seconds apart. The second launch follows the first by 0.50 seconds. At most two objects can be airborne in each lane.
  - A shared `MatchWaveSeed` generates an indexed list of normalized wave descriptors (`norm_x ∈ [0.15, 0.85]`, `norm_vx`, `apex_ratio`, `entity_kind`), which each `PlayerArena` consumes by wave index when `RUNNING` so both sides experience identical scoring potential inside their `640×720` lanes.
- **Scoring & Combos**:
  - Every sliced fruit awards **`+10` points**.
  - Slicing **`3` or more fruits** within a `0.22s` combo window awards a combo bonus of **`+10 × (count - 2)`** extra points and spawns a floating `"3x COMBO! +10"` callout.

### 9.2 Score-based questions (`data/questions.json`)
Stored as human-readable UTF-8 JSON so educators or players can freely add/edit questions in any text editor:

```json
{
  "questions": [
    {
      "id": "chemistry-13",
      "topic": "chemistry",
      "question": "Which gas makes up most of Earth's atmosphere?",
      "choices": ["Oxygen", "Nitrogen", "Carbon Dioxide", "Hydrogen"],
      "answer_index": 1
    }
  ]
}
```

**`QuestionBank` Contract (`src/data/question_bank.py`)**:
- Choose the topic using the current run's score after applying all points earned before the bomb. Use `history` for Philippine history below 150 points, `math` for basic mathematics from 150 through 299, and `chemistry` from 300 onward.
- Require a unique string ID, a known topic, a question of up to 90 characters, four distinct choices of up to 28 characters each, and an integer `answer_index` from 0 to 3.
- Skip malformed records with a warning. Use built-in questions for any topic with no valid entries.
- Shuffle each topic independently and exhaust it before reshuffling. Shuffle choices and remap the answer index on each draw.

### 9.3 Audio Pipeline (`src/audio/`)
- Initialized via `pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=512)` for `< 12 ms` sound trigger latency and `16` mixer channels.
- On startup (or via `scripts/setup_assets.py`), `sound_generator.py` checks `assets/sounds/` and deterministically synthesizes any missing `.wav` files using NumPy envelopes (so custom free-to-use CC0 `.wav` replacements dropped into `assets/sounds/` are preserved automatically):
  - `cut_1.wav`, `cut_2.wav`, `cut_3.wav` — crisp high-pass blade whoosh + resonant wet citrus pop (3 pitch variants picked randomly on every fruit cut).
  - `combo.wav` — bright ascending pentatonic chime on 3+ multi-cuts.
  - `bomb_explode.wav` — punchy sub-bass drop + filtered noise blast + metallic alarm resonance.
  - `hover_tick.wav` & `button_confirm.wav` — soft marimba tick on dwell start, crisp two-tone confirm at `1.0s` fill.
  - `quiz_tick.wav`, `quiz_correct.wav`, `quiz_wrong.wav` — last-3-second countdown pulse, ascending resume fanfare, descending buzzer sting.
  - `bgm_loop.wav` — seamless ~24-second upbeat stereo marimba/synth arcade loop played via `pygame.mixer.music.play(-1)` at `0.28` volume (smoothly ducked to `0.12` whenever any arena enters `QUIZ_PAUSED`).

---

## 10. End-to-End Frame Data Flow (`60 FPS` Main Loop)

1. **Clock Tick**: `dt = min(clock.tick(60) / 1000.0, 0.05)`. Process `pygame.QUIT`, `ESC` (exit), and `F11` (fullscreen toggle).
2. **Vision Poll**:
   - Check `LatestFrameSlot`: if `seq_id` advanced, convert RGB `ndarray` via `pygame.image.frombuffer`, apply cover-crop & dark twilight tint overlay (`alpha 155/255`) into `cached_ar_backdrop`.
   - Check `LatestLandmarksSlot`: update `FingerTrackManager` (match track IDs, apply speed-adaptive smoothing, update trailing deque of last `10` positions with timestamps for tapered blade rendering).
3. **State Update**:
   - `MenuState` / `GameOverState` / `MatchResultState`: feed primary `FingerTrack.smooth_pos` into `HoverButton.update(pos, dt)`. When a button reaches `progress >= 1.0`, play `button_confirm.wav` and transition state.
   - `PlaySPState`: update single `PlayerArena` with primary track.
   - `Play1v1State`: decrement `match_timer -= dt`; route left-zone track to `left_arena.update(...)` and right-zone track to `right_arena.update(...)`; transition to `MatchResultState` when `match_timer <= 0` or both arenas reach `ELIMINATED`.
4. **Render Pass**:
   - Blit `cached_ar_backdrop` (`1280×720`).
   - Render active state (`surface.set_clip(arena.viewport_rect)` isolates each 1v1 half for fruits, halves, juice particles, and per-side `QuizOverlay`).
   - Reset clip; render HUD, glowing multi-segment finger blade trail(s), and circular fingertip cursor / dwell indicator on top so the player's finger position is **always** visible over popups and buttons.
   - `pygame.display.flip()`.
