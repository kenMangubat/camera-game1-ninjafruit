# ORCHARD BLADE — UI & Visual Design Specification (`UI_DESIGN.md`)

## 1. Visual Direction & Ergonomic Principles

### Brand & Aesthetic: *Twilight Botanical Arcade*
- **Game Title**: **ORCHARD BLADE** *(Subtitle: Reflex & Trivia)*
- **Live AR Mirror Backdrop**: The horizontally mirrored webcam feed fills the `1280 × 720` canvas using a distortion-free center-cover crop, overlaid with a translucent **Twilight Wash** (`#0B1021` at `62%` opacity / alpha `158` + soft `48 px` edge vignette). Players immediately see their body positioning and physical hand movement in real time, while vibrant fruits, glowing blade trails, and frosted HUD cards maintain high contrast in any room lighting.
- **Safe Webcam Reach Zone (`[100..1180, 130..610]`)**: Webcams lose hand-landmark confidence when a palm nears the extreme edges of the camera frame. **Every interactive finger-dwell button across all screens** is positioned inside `x ∈ [100, 1180]`, `y ∈ [130, 610]` (and `60 px` away from the `x = 640` split line in 1v1) so players never stretch out of camera bounds.
- **100% Hands-Free Navigation**: Every interactive flow—Main Menu, Bomb Questions, Game Over, and 1v1 Results—uses large **1.0-second finger-dwell buttons** with unmistakable visual and audio feedback.

---

## 2. Color System (`src/ui/theme.py`)

Player 1 (**Solar Cyan**) and Player 2 (**Electric Orchid**) are chosen specifically to stand out starkly against green, red, orange, and gold fruits while remaining fully distinguishable under red-green color-vision deficiency.

| Token Name | Hex | RGB / RGBA | Usage |
| :--- | :--- | :--- | :--- |
| `BG_TWILIGHT_WASH` | `#0B1021` | `(11, 16, 33, 158)` | Translucent wash over live AR webcam backdrop |
| `BG_FALLBACK_DARK` | `#0F172A` | `(15, 23, 42)` | Solid backdrop when camera is initializing/disconnected |
| `PANEL_GLASS` | `#111827` | `(17, 24, 39, 218)` | Frosted dark slate fill for HUD cards, modals & buttons |
| `PANEL_GLASS_HOVER` | `#1E293B` | `(30, 41, 59, 238)` | Button background fill while finger is hovering |
| `PANEL_BORDER` | `#334155` | `(51, 65, 85)` | `2 px` crisp border on cards and idle buttons |
| `TEXT_PRIMARY` | `#F8FAFC` | `(248, 250, 252)` | Titles, scores, question prompts, button labels |
| `TEXT_SECONDARY` | `#94A3B8` | `(148, 163, 184)` | Subtitles, stat labels, category chips, helper hints |
| `TEXT_OUTLINE` | `#090D16` | `(9, 13, 22)` | `2 px` drop-shadow / stroke behind HUD numbers |
| `BLADE_P1_CORE` | `#ECFEFF` | `(236, 254, 255)` | Inner hot-white core of Single-Player & P1 blade |
| `BLADE_P1_GLOW` | `#22D3EE` | `(34, 211, 238)` | Outer **Solar Cyan** trail, P1 score accent & P1 cursor |
| `BLADE_P2_CORE` | `#FDF4FF` | `(253, 244, 255)` | Inner hot-white core of P2 blade |
| `BLADE_P2_GLOW` | `#E879F9` | `(232, 121, 249)` | Outer **Electric Orchid** trail, P2 score accent & P2 cursor |
| `ACCENT_PLAY` | `#10B981` | `(16, 185, 129)` | `PLAY` button accent, correct quiz answer, safe timer (`> 5s`) |
| `ACCENT_1V1` | `#8B5CF6` | `(139, 92, 246)` | `1V1` button accent & split-screen header badge |
| `ACCENT_DANGER` | `#EF4444` | `(239, 68, 68)` | `EXIT` button, bomb danger aura, wrong answer, timer `< 3s` |
| `ACCENT_GOLD` | `#FBBF24` | `(251, 191, 36)` | Combo callouts, crown icon, high-score badge, timer `3–5s` |

---

## 3. Typography Scale

Load fonts via `pygame.font.Font` if custom `.ttf` files exist in `assets/fonts/`, falling back cleanly via `pygame.font.SysFont` to built-in Windows 10/11 typefaces:
- **Display Stack** (`FONT_DISPLAY`): `["Bahnschrift", "Segoe UI Black", "Trebuchet MS", "Arial"]` (Bold)
- **UI / Body Stack** (`FONT_BODY`): `["Segoe UI Semibold", "Segoe UI", "Calibri", "Arial"]`
- **Timer / Tabular Stack** (`FONT_MONO`): `["Cascadia Mono", "Consolas", "Courier New"]` (Bold — prevents horizontal jitter during decimal countdowns)

| Style Token | Font Stack | Size (px) | Weight | Line Height | Where Used |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `HERO_TITLE` | `FONT_DISPLAY` | `72 px` | Bold | `80 px` | Main Menu `"ORCHARD BLADE"` title |
| `SCREEN_HEADER` | `FONT_DISPLAY` | `52 px` | Bold | `60 px` | `"GAME OVER"`, `"PLAYER 1 WINS!"`, `"IT'S A TIE!"` |
| `HUD_SCORE` | `FONT_DISPLAY` | `44 px` | Bold | `48 px` | Live score counters in SP & 1v1 |
| `HUD_CLOCK` | `FONT_MONO` | `36 px` | Bold | `40 px` | 1v1 `00:60` match clock & `09.4s` quiz timer digits |
| `BTN_PRIMARY` | `FONT_DISPLAY` | `28 px` | Bold | `32 px` | Menu & end-screen hover buttons |
| `QUIZ_PROMPT_SP` | `FONT_BODY` | `26 px` | Semibold | `34 px` | Question text in full-screen Single-Player modal |
| `QUIZ_PROMPT_1V1` | `FONT_BODY` | `20 px` | Semibold | `26 px` | Question text in half-screen 1v1 modal (`max 3 lines`) |
| `QUIZ_CHOICE_SP` | `FONT_BODY` | `22 px` | Semibold | `26 px` | Answer buttons `A–D` in Single-Player |
| `QUIZ_CHOICE_1V1` | `FONT_BODY` | `18 px` | Semibold | `22 px` | Answer buttons `A–D` in 1v1 half-screen |
| `BADGE_LABEL` | `FONT_DISPLAY` | `16 px` | Bold | `20 px` | Category pills, `"NEW BEST"`, camera status, `"3x COMBO"` |

---

## 4. Original Procedural Art Specification (`src/ui/art_baker.py`)

All gameplay sprites are **100% original procedural illustrations** baked once at startup onto `2×` supersampled `SRCALPHA` surfaces and downscaled with `pygame.transform.smoothscale` for crisp anti-aliased edges (with automatic override if `assets/images/<id>.png` exists).

| Entity ID | Hit Radius `R` | Visual Illustration Layers | Juice / FX Color |
| :--- | :---: | :--- | :--- |
| **Sunburst Melon** (`melon`) | `46 px` | Dark emerald rind (`#065F46`) with lighter jade stripes (`#10B981`), pale rind pith (`#D1FAE5`), vibrant coral-red flesh (`#F43F5E`), ring of 8 black teardrop seeds, white crescent specular highlight. | `#FB7185` (Coral Crimson) |
| **Blood Tangelo** (`tangelo`) | `38 px` | Bright tangerine outer peel (`#F97316`), thin cream pith (`#FEF3C7`), 8 radial ruby-orange citrus wedges (`#EA580C`), glossy top-left sheen. | `#FB923C` (Citrus Orange) |
| **Golden Mango** (`mango`) | `40 px` | Slightly tapered oval silhouette rotated cleanly; warm marigold-to-blush fill (`#FBBF24` + `#FB7185` cheek), small emerald stem leaf (`#22C55E`), golden core when split. | `#FACC15` (Mango Gold) |
| **Jade Star-Kiwi** (`kiwi`) | `34 px` | Warm bronze outer ring (`#92400E`), electric-lime flesh (`#84CC16`), pale cream 6-point starburst center (`#ECFCCB`) ringed by 12 tiny dark seeds. | `#A3E635` (Electric Lime) |
| **Ruby Berry** (`berry`) | `32 px` | Rounded heart-berry silhouette (`#E11D48`), 5-leaf bright green crown calyx (`#16A34A`), scattered golden seed dots (`#FDE047`), glossy highlight dot. | `#F43F5E` (Berry Magenta) |
| **Enigma Bomb** (`bomb`) | `40 px` | Matte obsidian iron sphere (`#1E293B`) with dark rim (`#0F172A`), metallic brass neck collar (`#D97706`), curved braided fuse emitting live flickering spark particles (`#FDE047`/`#EF4444`), pulsing crimson outer warning ring (`alpha 70..160`), and a bold **Harvest Gold `?` emblem** centered on the sphere. | `#EF4444` + `#FBBF24` (Ember & Sparks) |

### Sliced-Half Sprite Generation
When any fruit is cut along swipe angle $\theta$:
- Take the fruit's pre-baked circular/oval surface, rotate so the cut line is horizontal, split into upper and lower `SlicedHalf` surfaces with an exposed `3 px` bright pulp rim along the cut edge, and impart outward perpendicular impulse $\pm 115\text{ px/s}$ plus opposing spin $\pm 260^\circ/\text{s}$ as gravity pulls both halves off-screen.

---

## 5. Interactive Controls: Finger Cursor & 1-Second Dwell Button

### 5.1 Fingertip Blade & Cursor
- **Blade Ribbon Trail**: Connects the last `10` smoothed fingertip positions (`~150 ms` history). Rendered as tapered segments decreasing in thickness from `16 px` at the fingertip down to `2 px` at the tail, with an outer color glow (`BLADE_P1_GLOW` or `BLADE_P2_GLOW` at `45%` alpha) and a `6 px` bright white-tinted inner core.
- **Fingertip Reticle**: Always drawn at the topmost z-layer (`curr_smooth_pos`):
  - `7 px` solid glowing center dot.
  - `22 px` radius thin outer ring (`2 px` stroke).
  - When hovering over any `HoverButton`, draws a **high-contrast `4 px` clockwise `360°` arc** (`0°` at 12 o'clock $\rightarrow$ `360°` at `1.0s`) around the `26 px` radius of the fingertip so the player sees dwell progress directly under their finger *and* on the button simultaneously.

### 5.2 `HoverButton` States (`src/ui/hover_button.py`)
- **Geometry**: Rounded rectangle (`border_radius = 16 px`). Hit-box expands by `+8 px` padding once hovered (hysteresis) to prevent edge-chatter.
- **Timing**:
  - Screen-entry warm-up guard: `0.40s` before dwell starts accumulating.
  - Fill time to trigger: **`1.00s`** continuous hover.
  - Coyote grace decay: when finger leaves hit-box, `progress` decays at `2.5 / sec` (`0.40s` from full to zero) instead of snapping to `0`, absorbing 1–2 frame camera dropouts seamlessly.
- **Visual Progression**:
  1. **Idle (`progress == 0`)**: `PANEL_GLASS` fill, `2 px` `PANEL_BORDER` stroke, left accent bar (`6 px` wide in button's theme color), centered `TEXT_PRIMARY` label.
  2. **Hovering / Filling (`0 < progress < 1.0`)**: Card scales smoothly to `1.03×`; border brightens to button's accent color; a translucent horizontal progress bar (`accent` at `38%` alpha) sweeps left-to-right across the button interior proportional to `progress`; percent ring fills around fingertip.
  3. **Confirmed (`progress >= 1.0`)**: `0.15s` bright white-accent flash (`scale 1.06×`) + `button_confirm.wav` chime before executing action.

---

## 6. Screen-by-Screen Layouts (`1280 × 720` Coordinates)

### 6.1 Main Menu (`MenuState`)

```text
+----------------------------------------------------------------------------------+ (1280x720)
|  [● CAMERA READY: HAND DETECTED] (x=28,y=24, 290x38)           FPS: 60 (opt)     |
|                                                                                  |
|                          ✦  O R C H A R D   B L A D E  ✦                         | y=110..190
|                            SLICE FRUIT  •  OUTSMART BOMBS                        | y=198..225
|                                                                                  |
|                       +----------------------------------+                       |
|                       |  ▶   P L A Y   (SINGLE PLAYER)   |  (x=430, y=275,       |
|                       |      [========= 65%          ]   |   w=420, h=84)        |
|                       +----------------------------------+                       |
|                                                                                  |
|                       +----------------------------------+                       |
|                       |  ⚔   1 V 1   (SPLIT-SCREEN DUEL) |  (x=430, y=385,       |
|                       +----------------------------------+   w=420, h=84)        |
|                                                                                  |
|                       +----------------------------------+                       |
|                       |  ✕   E X I T                     |  (x=430, y=495,       |
|                       +----------------------------------+   w=420, h=84)        |
|                                                                                  |
|              Hold your index finger over any button for 1 second                 | y=635
+----------------------------------------------------------------------------------+
```

- **Camera Status Pill** (`Rect(28, 24, 300, 38)`):
  - Green dot (`#10B981`) + `"HAND TRACKING ACTIVE"` when at least 1 hand is visible.
  - Amber pulsing dot (`#FBBF24`) + `"RAISE INDEX FINGER TO START"` when camera is live with 0 hands.
  - Red dot (`#EF4444`) + `"CONNECTING WEBCAM..."` if camera is unavailable.
- **Title Block**: `"ORCHARD BLADE"` centered at `(640, 148)` in `HERO_TITLE` (`72 px`) with subtle `#22D3EE` $\rightarrow$ `#10B981` drop-glow; subtitle `"SLICE FRUIT  •  OUTSMART BOMBS"` at `(640, 208)` in `BADGE_LABEL` (`16 px`, letter-spaced, `#94A3B8`).
- **Buttons** (all centered horizontally at `x = 430`, `width = 420`, `height = 84`, `26 px` vertical gap—squarely inside the Safe Webcam Reach Zone):
  - `PLAY`: `Rect(430, 275, 420, 84)` — Emerald accent `#10B981`.
  - `1V1`: `Rect(430, 385, 420, 84)` — Orchid/Indigo accent `#8B5CF6`.
  - `EXIT`: `Rect(430, 495, 420, 84)` — Crimson accent `#EF4444`.
- **Ambient Motion**: 4 slow decorative background fruits drift gently across the side margins (`alpha 90`, non-interactive) to showcase the original art.

---

### 6.2 Single-Player Gameplay HUD (`PlaySPState`)

```text
+----------------------------------------------------------------------------------+
| +--------------------+                                    +--------------------+ |
| | SCORE         0140 |                                    |  [●]  [●]  [✕]     | |
| | BEST: 0320  TIER 3 |                                    |   ORCHARD SEALS    | |
| +--------------------+                                    +--------------------+ |
|  (x=24, y=20, 230x86)                                      (x=1046, y=20, 210x76)|
|                                 "3x COMBO! +10"                                  |
|                                       /                                          |
|                              [Sliced Melon Halves]                               |
|                                    /                                             |
|                                  (◎) <-- Solar Cyan Blade & Trail                |
|                                                                                  |
|                        [Rising Fruits & Sparking Enigma Bomb]                    |
+----------------------------------------------------------------------------------+
```

- **Score Card** (`Rect(24, 20, 230, 86)`): Frosted `PANEL_GLASS` card (`radius 14`). Displays `"SCORE"` (`14 px`, `#94A3B8`), live zero-padded or clean integer score (`44 px`, `#F8FAFC`, scales `1.18×` on point gain), `"BEST: <high_score>"` (`15 px`, `#FBBF24`), and difficulty badge (`"WAVE TIER 1..5"`, `#22D3EE`).
- **Lives Card — Orchard Seals** (`Rect(1046, 20, 210, 76)`): Displays `3` stylized `36 px` whole-fruit seal emblems. Intact seals glow emerald/gold; when an unsliced fruit drops off the bottom edge (`y > 760` while moving downward), a red edge-chevron flashes at the drop `x`-coordinate and one seal cracks & dims to `#334155`.
- **Post-Quiz Bomb Shield Indicator**: During the `0.75s` bomb-immunity grace window after surviving a question, a subtle cyan ring pulses around the fingertip cursor with `"DEFUSED!"` floating above.

---

### 6.3 Bomb Question Popup (`QuizOverlay`)

#### Variant A: Single-Player Full-Screen Modal (`PlaySPState`)
When a bomb is sliced in Single-Player, gameplay freezes in place beneath a dark vignette (`#090D16` at `alpha 185`), BGM ducks to `12%`, `bomb_explode.wav` plays, and the centered **Defusal Card** pops in (`Rect(250, 115, 780, 490)`):

```text
+----------------------------------------------------------------------------------+
|                       +----------------------------------+                       |
|                       |  💣 BOMB TRIGGERED! DEFUSE IT!   |                       |
|               +-------+----------------------------------+-------+               |
|               |  [SCIENCE]                           ⏱  07.4 s   | (x=250,y=115, |
|               |  [██████████████████████████░░░░░░░░░░] (bar)    |  w=780,h=490) |
|               |                                                  |               |
|               |   Which gas makes up most of Earth's             |               |
|               |   atmosphere?                                    |               |
|               |                                                  |               |
|               |   +--------------------+  +--------------------+ |               |
|               |   | [A]  Oxygen        |  | [B]  Nitrogen      | | (w=340, h=92) |
|               |   +--------------------+  +--------------------+ |               |
|               |   +--------------------+  +--------------------+ |               |
|               |   | [C]  Carbon Dioxide|  | [D]  Hydrogen      | | (w=340, h=92) |
|               |   +--------------------+  +--------------------+ |               |
|               |         Hold finger on correct answer (1s)       |               |
|               +--------------------------------------------------+               |
+----------------------------------------------------------------------------------+
```

- **Modal Card**: `Rect(250, 115, 780, 490)`, `PANEL_GLASS` (`alpha 240`), `3 px` pulsing border (shifts `#FBBF24` $\rightarrow$ `#EF4444` as timer drops).
- **10-Second Countdown Bar**: `Rect(290, 182, 700, 14)`, smooth horizontal depletion over `10.0s`:
  - `10.0s – 5.0s`: Emerald `#10B981`
  - `5.0s – 3.0s`: Harvest Gold `#FBBF24`
  - `3.0s – 0.0s`: Pulsing Crimson `#EF4444` + `quiz_tick.wav` every whole second (`3`, `2`, `1`).
- **Question Area**: `Rect(290, 212, 700, 96)`, centered `QUIZ_PROMPT_SP` (`26 px`), word-wrapped cleanly up to 2–3 lines.
- **2×2 Choice Grid** (all inside comfortable hand-hover reach):
  - Choice A: `Rect(290, 326, 338, 88)`
  - Choice B: `Rect(652, 326, 338, 88)`
  - Choice C: `Rect(290, 432, 338, 88)`
  - Choice D: `Rect(652, 432, 338, 88)`
  - Each button displays a circular letter badge (`A`/`B`/`C`/`D`) on the left and wrapped label text (`QUIZ_CHOICE_SP`, `22 px`).

#### Variant B: 1v1 Half-Screen Modal (`Play1v1State`)
In 1v1, a bomb freezes and covers **only the affected player's `640 × 720` half** (clipped strictly to `Rect(0, 0, 640, 720)` for P1 or `Rect(640, 0, 640, 720)` for P2):
- **Half-Screen Modal Card** (coordinates relative to that player's `640 px` half, `x_offset = 0` for P1, `640` for P2):
  - Card Bounds: `Rect(x_offset + 36, 128, 568, 476)` (leaves `36 px` margin from outer screen edge and `36 px` margin from the `x = 640` center divider so hovering near inner choices never crosses into the opponent's lane!).
  - Timer Bar: `Rect(x_offset + 60, 184, 520, 12)` + `08.2s` numeric readout.
  - Question Text: `Rect(x_offset + 60, 208, 520, 92)` in `QUIZ_PROMPT_1V1` (`20 px`, up to 3 lines).
  - **2×2 Compact-Tall Choice Buttons** (`250 × 84 px` each, `20 px` horizontal gap, `16 px` vertical gap):
    - Choice A: `Rect(x_offset + 60, 314, 250, 84)`
    - Choice B: `Rect(x_offset + 330, 314, 250, 84)`
    - Choice C: `Rect(x_offset + 60, 414, 250, 84)`
    - Choice D: `Rect(x_offset + 330, 414, 250, 84)`

---

### 6.4 1v1 Split-Screen Layout (`Play1v1State`)

```text
+----------------------------------------+-----------------------------------------+
| [P1 • CYAN]                  👑 0210   |   0180                  [P2 • ORCHID]   |
|               +------------------------+------------------------+                |
|               |                  ⏱   00 : 34                    |                |
|               +------------------------+------------------------+                |
|                                        ║                                         |
|     +----------------------------+     ║        [Active Fruits & Halves]         |
|     | 💣 BOMB! DEFUSE IN 06.8s   |     ║                   /                     |
|     | [██████████████░░░░░░]     |     ║                 (◎) Orchid Blade        |
|     | What is the capital of...? |     ║                                         |
|     | [A: ...]      [B: ...]     |     ║            "4x COMBO! +20"              |
|     | [C: ...]      [D: ...]     |     ║                                         |
|     +----------------------------+     ║                                         |
|       (P1 Paused in Quiz Modal)        ║         (P2 Continues Playing!)         |
+----------------------------------------+-----------------------------------------+
x=0                                    x=640                                  x=1280
```

- **Center Split Divider (`x = 640`)**: `4 px` solid vertical core (`#E2E8F0`) flanked by a `14 px` soft dual-tone glow (`#22D3EE` on left, `#E879F9` on right).
- **Central 60-Second Match Clock Pill** (`Rect(545, 16, 190, 62)`): Straddles `x = 640` at the top center. Displays `"TIME"` (`13 px`) and `01:00` $\rightarrow$ `00:00` in `HUD_CLOCK` (`36 px`). Turns gold at `00:15` and pulses crimson (`scale 1.0 -> 1.10` each second) during the final `10` seconds.
- **P1 HUD Header** (`Rect(20, 16, 235, 68)`): Left-aligned `"PLAYER 1"` tag in `#22D3EE`, `44 px` score, and animated gold crown `👑` whenever `p1.score > p2.score`.
- **P2 HUD Header** (`Rect(1025, 16, 235, 68)`): Right-aligned `"PLAYER 2"` tag in `#E879F9`, `44 px` score, and animated gold crown `👑` whenever `p2.score > p1.score`.
- **Per-Side Eliminated Overlay (`ELIMINATED` Sub-State)**:
  - If one player fails a Bomb Question before `00:00`, their `640 × 720` half dims with a crimson-tinted frost (`rgba(25, 10, 18, 190)`) and displays a centered badge (`Rect(x_offset + 90, 290, 460, 140)`):
    - `"KNOCKED OUT!"` (`36 px`, `#EF4444`)
    - `"SCORE LOCKED: 0210"` (`24 px`, `#F8FAFC`)
    - `"Opponent still playing..."` (`16 px`, `#94A3B8`)

---

### 6.5 Single-Player Game Over Screen (`GameOverState`)

- **Backdrop**: Dimmed live AR camera mirror (`alpha 195`) so the player clearly sees their finger cursor.
- **Summary Card** (`Rect(310, 105, 660, 330)`):
  - Header (`52 px`, `#EF4444`): `"GAME OVER"`
  - Defeat Cause Subtitle (`20 px`, `#FCA5A5`): e.g., `"BOMB DETONATED — WRONG ANSWER"`, `"BOMB TIMER EXPIRED"`, or `"ALL ORCHARD SEALS LOST"`.
  - Big Score Readout (`56 px`, `#F8FAFC`): Animated count-up from `0` to `final_score` over `0.6s`, accompanied by a shimmering gold `"★ NEW HIGH SCORE! ★"` pill (`#FBBF24`) if `final_score > previous_best`.
  - Stat Row (`18 px`, `#94A3B8`): `Fruits Sliced: 34   •   Best Combo: 5x   •   Bombs Defused: 2`.
- **Action Buttons** (1.0s Finger Dwell, safe zone):
  - `PLAY AGAIN`: `Rect(310, 470, 315, 86)` — Emerald accent `#10B981`.
  - `MAIN MENU`: `Rect(655, 470, 315, 86)` — Cyan/Slate accent `#22D3EE`.

---

### 6.6 1v1 Winner & Tie Screen (`MatchResultState`)

- **Header Banner** (centered at `y = 110`, `54 px` `SCREEN_HEADER`):
  - **P1 Victory (`p1.score > p2.score`)**: `"👑 PLAYER 1 WINS!"` in `#22D3EE` with Solar Cyan & Gold confetti particles falling across screen.
  - **P2 Victory (`p2.score > p1.score`)**: `"👑 PLAYER 2 WINS!"` in `#E879F9` with Electric Orchid & Gold confetti particles.
  - **Tie Match (`p1.score == p2.score`)**: `"⚔ IT'S A TIE! ⚔"` in `#FBBF24` with dual Cyan + Orchid confetti.
- **Side-by-Side Comparison Cards**:
  - **P1 Summary Card**: `Rect(190, 185, 425, 250)` — `3 px` `#22D3EE` border (glowing gold `4 px` border + `"WINNER"` ribbon if P1 won). Shows Final Score (`48 px`), Fruits Cut, Max Combo, and Status (`"SURVIVED 60s"` in emerald or `"KO'd BY BOMB"` in crimson).
  - **P2 Summary Card**: `Rect(665, 185, 425, 250)` — `3 px` `#E879F9` border (glowing gold `4 px` border + `"WINNER"` ribbon if P2 won). Same stat breakdown.
- **Action Buttons** (any active hand can dwell `1.0s` to select):
  - `REMATCH`: `Rect(310, 475, 315, 86)` — Orchid/Indigo accent `#8B5CF6`.
  - `MAIN MENU`: `Rect(655, 475, 315, 86)` — Cyan/Slate accent `#22D3EE`.

---

## 7. Animation & Visual Feedback Specification

| Event | Duration | Curve / Behavior | Visual Details |
| :--- | :---: | :--- | :--- |
| **Screen / Modal Pop-In** | `0.28s` | `ease_out_back` (`scale 0.86 -> 1.0`, `alpha 0 -> 255`) | Smooth card entrance; `0.40s` dwell guard prevents accidental instant clicks. |
| **Fruit Slice Impact** | `0.18s` – `0.55s` | Instant white slash line (`0.14s`) + ballistic particles (`0.55s`) | `14–20` colored juice droplets (`radius 3..8 px`, gravity `850 px/s²`, alpha fade) + brief `90 px` slash-streak line along swipe angle $\theta$. |
| **Floating Score / Combo Text** | `0.75s` | Drift upward `-55 px` with `ease_out_cubic` + fade over final `0.25s` | `"+10"` at cut midpoint; gold `"3x COMBO! +10"` (`scale 1.3×` pop) on multi-cuts. |
| **Bomb Explosion Shake** | `0.35s` | Damped sinusoidal offset $\pm 10\text{ px}$ decaying to `0` | **Viewport-scoped**: shakes full screen in SP, or *only* the triggered player's `640×720` viewport in 1v1 so the opponent's half never shakes! |
| **Quiz Answer Reveal** | `0.45s` (correct) / `0.90s` (wrong) | Pulse highlight | Correct: chosen button flashes `#10B981` + `"DEFUSED!"` banner. Wrong/Timeout: chosen button flashes `#EF4444`, correct button outlines `#10B981` for `0.90s` before `ELIMINATED` / `GAME OVER`. |
| **1v1 Match Start ("3-2-1-SLICE!")** | `2.2s` (`0.6s × 3 + 0.4s`) | Scale punch `1.5 -> 1.0` per beat | Gives both players a clear beat to raise one hand into their respective half before the 60-second clock begins. |
