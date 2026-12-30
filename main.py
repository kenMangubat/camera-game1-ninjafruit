"""Orchard Blade — live webcam slicing sandbox."""
from __future__ import annotations

import math
import threading
import time

import pygame

from src import config
from src.audio import AudioManager
from src.core.sandbox import SlicingSandbox
from src.vision import (
    CameraCaptureThread,
    CameraStatus,
    CoverCropMapper,
    FingerTrack,
    FingerTrackManager,
    HandTrackerThread,
    LatestFrameSlot,
    LatestLandmarksSlot,
)


def _build_vignette(width: int, height: int) -> pygame.Surface:
    """Create a subtle edge vignette overlay blended on top of the twilight wash."""
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    surf.fill(config.BG_TWILIGHT_WASH)
    border = 48
    for i in range(border):
        alpha = int(55 * (1.0 - i / border))
        pygame.draw.rect(surf, (5, 8, 18, alpha), pygame.Rect(i, i, width - 2 * i, height - 2 * i), 1)
    return surf


def _draw_blade(
    trail_surf: pygame.Surface,
    track: FingerTrack,
    glow_color: tuple[int, int, int],
    core_color: tuple[int, int, int],
) -> None:
    """Render the tapered ribbon and fingertip glow under the solid reticle."""
    pts = list(track.trail)
    n = len(pts)
    if n >= 2:
        for i in range(n - 1):
            frac = (i + 1) / (n - 1)  # 0 at tail -> 1 at fingertip
            p1 = (int(pts[i][0]), int(pts[i][1]))
            p2 = (int(pts[i + 1][0]), int(pts[i + 1][1]))
            outer_w = max(2, int(round(2 + 14 * frac)))
            inner_w = max(1, int(round(1 + 5 * frac)))
            glow_alpha = int(40 + 140 * frac)
            core_alpha = int(80 + 175 * frac)

            pygame.draw.line(trail_surf, (*glow_color, glow_alpha), p1, p2, outer_w)
            pygame.draw.circle(trail_surf, (*glow_color, glow_alpha), p2, outer_w // 2)
            pygame.draw.line(trail_surf, (*core_color, core_alpha), p1, p2, inner_w)
            pygame.draw.circle(trail_surf, (*core_color, core_alpha), p2, inner_w // 2)

    cx, cy = int(round(track.smooth_pos[0])), int(round(track.smooth_pos[1]))
    pygame.draw.circle(trail_surf, (*glow_color, 90), (cx, cy), 14)


def _draw_pill(
    screen: pygame.Surface,
    rect: pygame.Rect,
    dot_color: tuple[int, int, int] | None,
    text: str,
    font: pygame.font.Font,
) -> None:
    panel = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(panel, config.PANEL_GLASS, panel.get_rect(), border_radius=12)
    pygame.draw.rect(panel, config.PANEL_BORDER, panel.get_rect(), width=2, border_radius=12)
    screen.blit(panel, rect.topleft)

    text_x = rect.x + 16
    if dot_color is not None:
        pygame.draw.circle(screen, dot_color, (rect.x + 20, rect.centery), 6)
        text_x = rect.x + 36
    label = font.render(text, True, config.TEXT_PRIMARY)
    screen.blit(label, (text_x, rect.centery - label.get_height() // 2))


def main() -> int:
    AudioManager.pre_init_mixer()
    pygame.init()
    flags = pygame.SCALED
    fullscreen = False
    screen = pygame.display.set_mode((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), flags)
    pygame.display.set_caption(f"{config.WINDOW_TITLE} — Slicing Sandbox")
    clock = pygame.time.Clock()
    audio = AudioManager()
    audio.start_bgm()

    font_badge = pygame.font.SysFont(["Bahnschrift", "Segoe UI", "Arial"], 16, bold=True)
    font_mono = pygame.font.SysFont(["Cascadia Mono", "Consolas", "Courier New"], 16, bold=True)
    font_hint = pygame.font.SysFont(["Segoe UI", "Calibri", "Arial"], 18)
    hint = font_hint.render(
        "Swipe through the fruit    •    Bombs are inactive    |    M Mute    |    F11 Fullscreen    |    Esc Quit",
        True,
        config.TEXT_PRIMARY,
    )
    hint_panel = pygame.Surface((hint.get_width() + 36, 38), pygame.SRCALPHA)
    pygame.draw.rect(hint_panel, config.PANEL_GLASS, hint_panel.get_rect(), border_radius=19)
    hint_panel.blit(hint, hint.get_rect(center=hint_panel.get_rect().center))
    hint_rect = hint_panel.get_rect(midbottom=(config.SPLIT_X, config.SCREEN_HEIGHT - 14))

    twilight_overlay = _build_vignette(config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
    trail_surf = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), pygame.SRCALPHA)
    cached_ar_backdrop = pygame.Surface((config.SCREEN_WIDTH, config.SCREEN_HEIGHT))
    cached_ar_backdrop.fill(config.BG_FALLBACK_DARK)

    stop_event = threading.Event()
    frame_slot = LatestFrameSlot()
    landmarks_slot = LatestLandmarksSlot()

    camera_thread = CameraCaptureThread(frame_slot=frame_slot, stop_event=stop_event)
    tracker_thread = HandTrackerThread(
        frame_slot=frame_slot,
        landmarks_slot=landmarks_slot,
        stop_event=stop_event,
    )
    track_manager = FingerTrackManager(allow_fast_solo_swipes=True)
    sandbox = SlicingSandbox(screen.get_rect())

    camera_thread.start()
    tracker_thread.start()

    last_frame_seq = 0
    last_det_seq = 0
    mapper = CoverCropMapper(config.CAMERA_REQ_WIDTH, config.CAMERA_REQ_HEIGHT)

    running = True
    try:
        while running:
            dt = min(clock.tick(config.TARGET_FPS) / 1000.0, config.MAX_DT)
            now_s = time.perf_counter()

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif event.key == pygame.K_m:
                        audio.toggle_mute()
                    elif event.key == pygame.K_F11:
                        fullscreen = not fullscreen
                        new_flags = pygame.SCALED | (pygame.FULLSCREEN if fullscreen else 0)
                        screen = pygame.display.set_mode(
                            (config.SCREEN_WIDTH, config.SCREEN_HEIGHT), new_flags
                        )

            # 1. Poll newest camera frame (only convert surface when seq_id increments)
            frame_snap = frame_slot.get()
            if frame_snap is not None and frame_snap.seq_id > last_frame_seq:
                last_frame_seq = frame_snap.seq_id
                if (
                    frame_snap.width != mapper.cam_width
                    or frame_snap.height != mapper.cam_height
                ):
                    mapper = CoverCropMapper(
                        frame_snap.width,
                        frame_snap.height,
                        config.SCREEN_WIDTH,
                        config.SCREEN_HEIGHT,
                    )
                ar_surf = mapper.frame_to_surface(frame_snap.rgb_frame)
                cached_ar_backdrop.blit(ar_surf, (0, 0))
                cached_ar_backdrop.blit(twilight_overlay, (0, 0))
            elif camera_thread.status == CameraStatus.DISCONNECTED:
                cached_ar_backdrop.fill(config.BG_FALLBACK_DARK)

            # 2. Poll newest hand detections
            det_snap = landmarks_slot.get()
            swipes = None
            if det_snap is not None and det_snap.det_seq > last_det_seq:
                last_det_seq = det_snap.det_seq
                det_mapper = (
                    mapper
                    if (
                        det_snap.frame_width == mapper.cam_width
                        and det_snap.frame_height == mapper.cam_height
                    )
                    else CoverCropMapper(
                        det_snap.frame_width,
                        det_snap.frame_height,
                        config.SCREEN_WIDTH,
                        config.SCREEN_HEIGHT,
                    )
                )
                screen_pts = [
                    det_mapper.map_normalized(u, v) for (u, v) in det_snap.fingertips_norm
                ]
                track_manager.update_detections(screen_pts, now_s)
                swipes = [
                    (track.prev_slice_pos, track.smooth_pos, track.speed_px_s)
                    for track in track_manager.tracks if track.last_seen_s == now_s
                ]
            else:
                track_manager.tick(now_s)

            # 3. Consume each detection once, then render underneath the blades.
            sandbox.update(dt, swipes)
            for _ in range(min(sandbox.last_sliced_count, 3)):
                audio.play_cut()
            if sandbox.last_combo_count >= config.COMBO_MIN_COUNT:
                audio.play_combo()
            track_manager.advance_all_slice_segments()
            screen.blit(cached_ar_backdrop, (0, 0))
            trail_surf.fill((0, 0, 0, 0))
            sandbox.draw(screen, trail_surf, now_s)

            # Render all active finger blades (Cyan on left half, Orchid on right half)
            active_tracks = track_manager.tracks
            reticles = []
            for track in active_tracks:
                glow, core = (
                    (config.BLADE_P1_GLOW, config.BLADE_P1_CORE)
                    if track.smooth_pos[0] < config.SPLIT_X
                    else (config.BLADE_P2_GLOW, config.BLADE_P2_CORE)
                )
                _draw_blade(trail_surf, track, glow, core)
                reticles.append((track.smooth_pos, glow, core))
            screen.blit(trail_surf, (0, 0))

            # 4. Status & FPS telemetry pills
            cam_status = camera_thread.status
            if tracker_thread.error:
                dot_col = config.ACCENT_DANGER
                status_text = f"TRACKER ERROR: {tracker_thread.error[:38]}"
            elif cam_status == CameraStatus.DISCONNECTED:
                dot_col = config.ACCENT_DANGER
                status_text = "WEBCAM NOT DETECTED — RECONNECTING..."
            elif cam_status == CameraStatus.INITIALIZING:
                dot_col = config.ACCENT_GOLD
                status_text = "CONNECTING WEBCAM..."
            elif active_tracks:
                dot_col = config.ACCENT_PLAY
                status_text = f"HAND TRACKING ACTIVE ({len(active_tracks)} HAND{'S' if len(active_tracks) != 1 else ''})"
            else:
                pulse = 0.5 + 0.5 * math.sin(now_s * 5.0)
                dot_col = (
                    int(config.ACCENT_GOLD[0] * (0.6 + 0.4 * pulse)),
                    int(config.ACCENT_GOLD[1] * (0.6 + 0.4 * pulse)),
                    int(config.ACCENT_GOLD[2] * (0.6 + 0.4 * pulse)),
                )
                status_text = "RAISE YOUR INDEX FINGER TO SLICE"

            _draw_pill(screen, pygame.Rect(24, 20, 390, 40), dot_col, status_text, font_badge)

            fps_text = (
                f"RENDER {clock.get_fps():4.1f} FPS  |  "
                f"CAM {camera_thread.fps:4.1f} FPS  |  "
                f"TRACK {tracker_thread.fps:4.1f} FPS"
            )
            _draw_pill(
                screen,
                pygame.Rect(config.SCREEN_WIDTH - 494, 20, 470, 40),
                None,
                fps_text,
                font_mono,
            )

            screen.blit(hint_panel, hint_rect)
            for pos, glow, core in reticles:
                pygame.draw.circle(screen, glow, pos, 22, 2)
                pygame.draw.circle(screen, core, pos, 7)

            pygame.display.flip()
    finally:
        stop_event.set()
        frame_slot.wake()
        camera_thread.join(timeout=1.5)
        tracker_thread.join(timeout=1.5)
        audio.close()
        pygame.quit()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
