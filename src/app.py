"""GameApp: native HiDPI 60 FPS display controller, vision pipeline, audio and states."""
from __future__ import annotations

import os
import threading
import time

import pygame

from src import config
from src.audio import AudioManager
from src.states import BaseState, GameOverState, MatchResultState, MenuState, Play1v1State, PlaySPState
from src.states.training_state import TrainingState
from src.vision.personalization import FingerProfile
from src.ui.art_baker import bake_sprites
from src.ui.theme import (
    Colors,
    FontBook,
    UIScaler,
    build_twilight_vignette,
    draw_glass_panel,
    enable_windows_dpi_awareness,
)
from src.vision import (
    CameraCaptureThread,
    CameraStatus,
    CoverCropMapper,
    FingerTrackManager,
    HandTrackerThread,
    LatestFrameSlot,
    LatestLandmarksSlot,
)


class GameApp:
    """Top-level 60 FPS application controller rendering at 1:1 native physical monitor pixels."""

    def __init__(
        self,
        *,
        start_vision: bool = True,
        start_audio: bool = True,
        start_fullscreen: bool = config.DEFAULT_FULLSCREEN,
        initial_state: str = "menu",
    ) -> None:
        self._start_vision = start_vision
        self._start_audio = start_audio
        self._initial_state = initial_state
        self.training_only = initial_state == "training"

        enable_windows_dpi_awareness()
        AudioManager.pre_init_mixer()
        pygame.init()

        self.fullscreen: bool = False
        self.is_minimized: bool = False
        self.show_debug_fps: bool = False
        self.scaler: UIScaler = UIScaler()
        self._last_ar_rgb = None
        self._icon_surface: pygame.Surface | None = self._load_app_icon()
        if self._icon_surface is not None:
            pygame.display.set_icon(self._icon_surface)

        self.screen = self._open_surface(start_fullscreen)
        pygame.display.set_caption(config.WINDOW_TITLE)
        self.clock = pygame.time.Clock()

        self.fonts = FontBook(scale=self.scaler.scale)
        self.sprites = bake_sprites(pixel_scale=self.scaler.scale)
        self.audio = AudioManager(auto_generate=start_audio)
        self.high_score: int = 0

        phys_w, phys_h = self.screen.get_size()
        self._twilight_overlay = build_twilight_vignette(phys_w, phys_h)
        self._effects_surf = pygame.Surface((phys_w, phys_h), pygame.SRCALPHA)
        self._cached_ar_backdrop = pygame.Surface((phys_w, phys_h))
        self._cached_ar_backdrop.fill(Colors.BG_FALLBACK_DARK)

        # Vision pipeline (landmarks map to 1280x720 logical space; video backdrop maps to physical view)
        self._stop_event = threading.Event()
        self._frame_slot = LatestFrameSlot()
        self._landmarks_slot = LatestLandmarksSlot()
        self._camera_thread: CameraCaptureThread | None = None
        self._tracker_thread: HandTrackerThread | None = None
        self.profile = FingerProfile.load(config.FINGER_PROFILE_PATH)
        self.training_samples = []
        self._swipe_anchor = None
        self._logical_mapper = CoverCropMapper(
            config.CAMERA_REQ_WIDTH,
            config.CAMERA_REQ_HEIGHT,
            config.SCREEN_WIDTH,
            config.SCREEN_HEIGHT,
        )
        self._video_mapper = CoverCropMapper(
            config.CAMERA_REQ_WIDTH,
            config.CAMERA_REQ_HEIGHT,
            self.scaler.view_width,
            self.scaler.view_height,
        )
        self._last_frame_seq: int = 0
        self._last_det_seq: int = 0
        self.frame_swipes: list[tuple[tuple[float, float], tuple[float, float], float]] = []
        self.track_manager = FingerTrackManager(
            allow_fast_solo_swipes=True,
            single_hand_mode=True,
        )

        self.track_manager.set_profile(self.profile)
        self.states: dict[str, BaseState] = {}
        self.active_state_name: str = ""
        self.active_state: BaseState | None = None
        self.running: bool = False

        self._register_states()

    def _register_states(self) -> None:
        self.states = {
            "training": TrainingState(self),
            "menu": MenuState(self),
            "play_sp": PlaySPState(self),
            "play_1v1": Play1v1State(self),
            "match_result": MatchResultState(self),
            "game_over": GameOverState(self),
        }

    @staticmethod
    def _load_app_icon() -> pygame.Surface | None:
        if not config.APP_ICON_PNG_PATH.exists():
            return None
        try:
            raw = pygame.image.load(str(config.APP_ICON_PNG_PATH))
            return pygame.transform.smoothscale(raw, (256, 256))
        except pygame.error:
            return None

    def _open_surface(self, fullscreen: bool) -> pygame.Surface:
        """Open a 1:1 native physical-pixel display surface (never bilinearly stretched by SCALED)."""
        is_dummy = os.environ.get("SDL_VIDEODRIVER") == "dummy"
        if fullscreen:
            try:
                if is_dummy:
                    target_size = (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
                else:
                    desktop_sizes = pygame.display.get_desktop_sizes()
                    target_size = (
                        desktop_sizes[0]
                        if desktop_sizes
                        else (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
                    )
                surf = pygame.display.set_mode(target_size, pygame.FULLSCREEN)
                if self._icon_surface is not None:
                    pygame.display.set_icon(self._icon_surface)
                self.fullscreen = True
                self.scaler = UIScaler.for_surface(*surf.get_size())
                return surf
            except pygame.error:
                pass

        surf = pygame.display.set_mode((config.SCREEN_WIDTH, config.SCREEN_HEIGHT), 0)
        if self._icon_surface is not None:
            pygame.display.set_icon(self._icon_surface)
        self.fullscreen = False
        self.scaler = UIScaler.for_surface(*surf.get_size())
        return surf

    def _rebuild_display_resources(self) -> None:
        phys_w, phys_h = self.screen.get_size()
        self.fonts = FontBook(scale=self.scaler.scale)
        self.sprites = bake_sprites(pixel_scale=self.scaler.scale)
        self._twilight_overlay = build_twilight_vignette(phys_w, phys_h)
        self._effects_surf = pygame.Surface((phys_w, phys_h), pygame.SRCALPHA)
        self._cached_ar_backdrop = pygame.Surface((phys_w, phys_h))
        self._cached_ar_backdrop.fill(Colors.BG_FALLBACK_DARK)
        self._video_mapper = CoverCropMapper(
            self._logical_mapper.cam_width,
            self._logical_mapper.cam_height,
            self.scaler.view_width,
            self.scaler.view_height,
        )
        if self._last_ar_rgb is not None:
            self._refresh_ar_backdrop(self._last_ar_rgb)
        for state in self.states.values():
            state.on_display_resize()

    def _refresh_ar_backdrop(self, rgb_frame) -> None:
        self._cached_ar_backdrop.fill(Colors.BG_FALLBACK_DARK)
        ar_surf = self._video_mapper.frame_to_surface(rgb_frame)
        self._cached_ar_backdrop.blit(ar_surf, (self.scaler.offset_x, self.scaler.offset_y))
        self._cached_ar_backdrop.blit(self._twilight_overlay, (0, 0))

    @property
    def camera_status(self) -> CameraStatus:
        if self._camera_thread is None:
            return CameraStatus.DISCONNECTED
        return self._camera_thread.status

    @property
    def camera_fps(self) -> float:
        return self._camera_thread.fps if self._camera_thread is not None else 0.0

    @property
    def tracker_fps(self) -> float:
        return self._tracker_thread.fps if self._tracker_thread is not None else 0.0

    @property
    def tracker_error(self) -> str | None:
        return self._tracker_thread.error if self._tracker_thread is not None else None

    def set_hand_mode(self, *, single_hand: bool) -> None:
        """Enforce 1-hand fast tracking for Menu/SP and multi-hand only in 1v1."""
        self.track_manager.set_single_hand_mode(single_hand)
        if self._tracker_thread is not None:
            self._tracker_thread.set_max_hands(
                config.MP_SINGLE_HANDS if single_hand else config.MP_NUM_HANDS
            )

    def apply_profile(self, profile: FingerProfile | None) -> None:
        self.profile = profile
        self.track_manager.set_profile(profile)
        if self._tracker_thread is not None:
            self._tracker_thread.set_profile(profile)

    def set_finger_calibration(self, enabled: bool) -> None:
        if self._tracker_thread is not None:
            self._tracker_thread.set_calibrating(enabled)

    def change_state(self, state_name: str, **kwargs) -> None:
        self._swipe_anchor = None
        if state_name not in self.states:
            raise KeyError(f"Unknown game state: {state_name!r}")
        if self.active_state is not None:
            self.active_state.on_exit()
        self.set_hand_mode(single_hand=state_name not in ("play_1v1", "match_result"))
        self.track_manager.reset_all_slice_segments()
        self.active_state_name = state_name
        self.active_state = self.states[state_name]
        self.active_state.on_enter(**kwargs)

    def request_quit(self) -> None:
        self.running = False

    def _toggle_fullscreen(self) -> None:
        prev_scale = self.scaler.scale
        prev_size = self.screen.get_size()
        self.screen = self._open_surface(not self.fullscreen)
        if self.screen.get_size() != prev_size or self.scaler.scale != prev_scale:
            self._rebuild_display_resources()

    def minimize_window(self) -> None:
        """Minimize the game to the OS taskbar and pause gameplay until restored."""
        try:
            pygame.display.iconify()
        except pygame.error:
            pass
        self._on_minimized()

    def _on_minimized(self) -> None:
        self._swipe_anchor = None
        if not self.is_minimized:
            self.is_minimized = True
            self.audio.pause_bgm()

    def _on_restored(self) -> None:
        if self.is_minimized:
            self.is_minimized = False
            latest = self._landmarks_slot.get()
            if latest is not None:
                self._last_det_seq = latest.det_seq
            self.track_manager.reset_all_slice_segments()
            self.audio.unpause_bgm()

    def _poll_vision(self, now_s: float, dt: float) -> bool:
        """Poll latest camera frame & landmark detection. Returns True if a new detection arrived."""
        frame_snap = self._frame_slot.get()
        if frame_snap is not None and frame_snap.seq_id > self._last_frame_seq:
            self._last_frame_seq = frame_snap.seq_id
            if (
                frame_snap.width != self._logical_mapper.cam_width
                or frame_snap.height != self._logical_mapper.cam_height
            ):
                self._logical_mapper = CoverCropMapper(
                    frame_snap.width,
                    frame_snap.height,
                    config.SCREEN_WIDTH,
                    config.SCREEN_HEIGHT,
                )
                self._video_mapper = CoverCropMapper(
                    frame_snap.width,
                    frame_snap.height,
                    self.scaler.view_width,
                    self.scaler.view_height,
                )
            self._last_ar_rgb = frame_snap.rgb_frame
            self._refresh_ar_backdrop(frame_snap.rgb_frame)
        elif self._camera_thread is not None and self.camera_status == CameraStatus.DISCONNECTED:
            self._last_ar_rgb = None
            self._cached_ar_backdrop.fill(Colors.BG_FALLBACK_DARK)

        self.frame_swipes.clear()
        self.training_samples.clear()
        samples = self._landmarks_slot.since(self._last_det_seq)
        for index, det_snap in enumerate(samples):
            if index:
                self.track_manager.advance_all_slice_segments()
            self._last_det_seq = det_snap.det_seq
            det_mapper = (
                self._logical_mapper
                if (
                    det_snap.frame_width == self._logical_mapper.cam_width
                    and det_snap.frame_height == self._logical_mapper.cam_height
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
            hint = getattr(det_snap, "recovery_norm", None)
            preview = getattr(det_snap, "preview_norm", None)
            blocked = getattr(det_snap, "tip_blocked", False)
            if blocked:
                self._swipe_anchor = None
            palm = getattr(det_snap, "palm_size", None)
            if self.active_state_name == "training":
                self.training_samples.append((det_snap.timestamp_ns * 1e-9,
                                              screen_pts[0] if screen_pts else None,
                                              det_snap.pose_features, palm, det_snap.index_axis))
            sample_time = now_s - (samples[-1].timestamp_ns - det_snap.timestamp_ns) * 1e-9
            self.track_manager.update_detections(
                screen_pts, sample_time,
                sample_s=det_snap.timestamp_ns * 1e-9,
                palm_size=palm if self.active_state_name == "play_sp" else None,
                tip_blocked=blocked,
                preview_point=det_mapper.map_normalized(*preview) if preview is not None else None,
                recovery_point=det_mapper.map_normalized(*hint) if hint is not None else None,
            )
            if self.active_state_name == "play_1v1":
                self.active_state.capture_swipes()
            elif self.active_state_name == "play_sp":
                track = self.track_manager.get_primary_track()
                if track is not None and track.observed:
                    start, end, speed = track.prev_slice_pos, track.smooth_pos, track.speed_px_s
                    state = self.states["play_sp"]
                    playing = state.calibration_gate.is_complete and state.quiz is None
                    if playing and start == end and self._swipe_anchor is not None:
                        stamp, point = self._swipe_anchor
                        if getattr(det_snap, "confirmed_from_ns", None) == stamp:
                            start = point
                            speed = pygame.Vector2(start).distance_to(end) * 1e9 / (det_snap.timestamp_ns - stamp)
                    self._swipe_anchor = (det_snap.timestamp_ns, end) if playing else None
                    self.frame_swipes.append((start, end, speed))
        if samples:
            self.track_manager.step_all_tails(dt)
            return True

        self.track_manager.tick(now_s, dt=dt)
        return False

    def _draw_debug_overlay(self) -> None:
        logical_rect = pygame.Rect(config.SCREEN_WIDTH - 410, 22, 382, 58)
        if self.active_state_name in ("play_1v1", "match_result"):
            logical_rect.midbottom = (config.SPLIT_X, config.SCREEN_HEIGHT - 14)
        p_rect = draw_glass_panel(
            self.screen,
            logical_rect,
            border=(56, 189, 248, 130),
            border_radius=19,
            shadow=False,
            scaler=self.scaler,
        )
        fps_text = (
            f"RND {self.clock.get_fps():4.1f}  |  "
            f"CAM {self.camera_fps:4.1f}  |  "
            f"TRK {self.tracker_fps:4.1f} FPS"
        )
        surf = self.fonts.mono_small.render(fps_text, True, Colors.TEXT_PRIMARY)
        self.screen.blit(surf, surf.get_rect(center=(p_rect.centerx, p_rect.y + self.scaler.px(18))))
        track = self.track_manager.get_primary_track()
        status = "SEARCHING"
        if track is not None:
            if track.observed:
                status = "LIVE"
            elif track.recovery_pos is not None:
                status = "IMAGE MATCH"
            elif track.speed_px_s >= config.SWIPE_MIN_SPEED:
                status = "PREDICTING"
            else:
                status = "HOLD"
        reading = self._landmarks_slot.get()
        if track and track.tip_blocked:
            status = "TIP HOLD"
        elif getattr(reading, "rechecked", False):
            status = "RECHECK"
        samples = getattr(reading, "calibration_samples", 0)
        detail = f"INDEX {status}  |  CAL {samples}"
        if getattr(reading, "low_light", False):
            detail += "  |  DIM"
        if track and track.far:
            detail += "  |  FAR"
        info = self.fonts.mono_small.render(detail, True, Colors.HERO_ACCENT_CYAN)
        self.screen.blit(info, info.get_rect(center=(p_rect.centerx, p_rect.y + self.scaler.px(39))))

    def _draw_camera_disconnected_banner(self) -> None:
        sc = self.scaler
        panel = draw_glass_panel(
            self.screen,
            pygame.Rect(config.SPLIT_X - 245, config.SCREEN_HEIGHT - 84, 490, 54),
            fill=(28, 12, 18, 228),
            border=(*Colors.ACCENT_DANGER, 200),
            border_radius=27,
            shadow=True,
            scaler=sc,
        )
        cx, cy = panel.x + sc.px(26), panel.centery
        pygame.draw.circle(self.screen, Colors.ACCENT_DANGER, (cx, cy), sc.px(6, minimum=4))
        label = self.fonts.pill_label.render(
            "Webcam Not Detected — Reconnecting...", True, Colors.TEXT_PRIMARY
        )
        self.screen.blit(label, (panel.x + sc.px(44), cy - label.get_height() // 2))

    def step(self, dt: float, now_s: float) -> None:
        """Advance one single frame (used by run() and headless integration tests)."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.request_quit()
            elif event.type == pygame.WINDOWMINIMIZED:
                self._on_minimized()
            elif event.type in (pygame.WINDOWRESTORED, pygame.WINDOWFOCUSGAINED):
                if self.is_minimized:
                    self._on_restored()
            elif event.type == pygame.KEYDOWN:
                alt_enter = (
                    event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
                    and bool(event.mod & pygame.KMOD_ALT)
                )
                if event.key == pygame.K_F11 or alt_enter:
                    self._toggle_fullscreen()
                elif event.key == pygame.K_F10:
                    self.minimize_window()
                elif event.key == pygame.K_F3:
                    self.show_debug_fps = not self.show_debug_fps
                elif event.key == pygame.K_m:
                    self.audio.toggle_mute()
                elif not self.is_minimized and self.active_state is not None:
                    self.active_state.handle_event(event)
            elif not self.is_minimized and self.active_state is not None:
                self.active_state.handle_event(event)

        if not self.running or self.is_minimized:
            return

        has_new_det = self._poll_vision(now_s, dt)
        if self.active_state is not None:
            self.active_state.update(dt, now_s, has_new_det)
        self.track_manager.advance_all_slice_segments()

        if not self.running:
            return

        self.screen.blit(self._cached_ar_backdrop, (0, 0))
        self._effects_surf.fill((0, 0, 0, 0))
        if self.active_state is not None:
            self.active_state.render(self.screen, self._effects_surf, now_s)
        if (
            self._camera_thread is not None
            and self.camera_status == CameraStatus.DISCONNECTED
            and self.active_state_name not in ("menu", "training")
        ):
            self._draw_camera_disconnected_banner()
        if self.show_debug_fps:
            self._draw_debug_overlay()
        pygame.display.flip()

    def start(self) -> None:
        """Start background threads, BGM, and initial state."""
        if self._start_vision:
            self._camera_thread = CameraCaptureThread(
                frame_slot=self._frame_slot, stop_event=self._stop_event
            )
            self._tracker_thread = HandTrackerThread(
                profile=self.profile,
                frame_slot=self._frame_slot,
                landmarks_slot=self._landmarks_slot,
                stop_event=self._stop_event,
            )
            self._camera_thread.start()
            self._tracker_thread.start()
        if self._start_audio:
            self.audio.start_bgm()
        self.running = True
        self.change_state(self._initial_state)

    def shutdown(self) -> None:
        """Stop all worker threads, audio, and Pygame cleanly."""
        self.running = False
        if self.active_state is not None:
            self.active_state.on_exit()
            self.active_state = None
        self._stop_event.set()
        self._frame_slot.wake()
        if self._camera_thread is not None:
            self._camera_thread.join(timeout=1.5)
            self._camera_thread = None
        if self._tracker_thread is not None:
            self._tracker_thread.join(timeout=1.5)
            self._tracker_thread = None
        self.audio.close()
        pygame.quit()

    def run(self) -> int:
        try:
            self.start()
            while self.running:
                target_fps = 15 if self.is_minimized else config.TARGET_FPS
                dt = min(self.clock.tick(target_fps) / 1000.0, config.MAX_DT)
                now_s = time.perf_counter()
                self.step(dt, now_s)
        finally:
            self.shutdown()
        return 0
