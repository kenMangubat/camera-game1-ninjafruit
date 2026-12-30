"""GameApp: owns the Pygame display and clock, vision pipeline, audio and the active state. See ARCHITECTURE.md 10. (Task 5)"""
from __future__ import annotations

import threading
import time

import pygame

from src import config
from src.audio import AudioManager
from src.states import BaseState, MenuState, Play1v1State, PlaySPState
from src.ui.art_baker import bake_sprites
from src.ui.theme import Colors, FontBook, build_twilight_vignette, draw_glass_panel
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
    """Top-level 60 FPS application controller owning display, vision threads, audio, and states."""

    def __init__(
        self,
        *,
        start_vision: bool = True,
        start_audio: bool = True,
        initial_state: str = "menu",
    ) -> None:
        self._start_vision = start_vision
        self._start_audio = start_audio
        self._initial_state = initial_state

        AudioManager.pre_init_mixer()
        pygame.init()

        self.fullscreen: bool = False
        self.show_debug_fps: bool = False
        self.screen = pygame.display.set_mode(
            (config.SCREEN_WIDTH, config.SCREEN_HEIGHT), pygame.SCALED
        )
        pygame.display.set_caption(config.WINDOW_TITLE)
        self.clock = pygame.time.Clock()

        self.fonts = FontBook()
        self.sprites = bake_sprites()
        self.audio = AudioManager(auto_generate=start_audio)
        self.high_score: int = 0

        self._twilight_overlay = build_twilight_vignette(
            config.SCREEN_WIDTH, config.SCREEN_HEIGHT
        )
        self._effects_surf = pygame.Surface(
            (config.SCREEN_WIDTH, config.SCREEN_HEIGHT), pygame.SRCALPHA
        )
        self._cached_ar_backdrop = pygame.Surface(
            (config.SCREEN_WIDTH, config.SCREEN_HEIGHT)
        )
        self._cached_ar_backdrop.fill(Colors.BG_FALLBACK_DARK)

        # Vision pipeline (always created; background threads only started if start_vision=True)
        self._stop_event = threading.Event()
        self._frame_slot = LatestFrameSlot()
        self._landmarks_slot = LatestLandmarksSlot()
        self._camera_thread: CameraCaptureThread | None = None
        self._tracker_thread: HandTrackerThread | None = None
        self._mapper = CoverCropMapper(config.CAMERA_REQ_WIDTH, config.CAMERA_REQ_HEIGHT)
        self._last_frame_seq: int = 0
        self._last_det_seq: int = 0
        self.track_manager = FingerTrackManager(allow_fast_solo_swipes=True)

        self.states: dict[str, BaseState] = {}
        self.active_state_name: str = ""
        self.active_state: BaseState | None = None
        self.running: bool = False

        self._register_states()

    def _register_states(self) -> None:
        self.states = {
            "menu": MenuState(self),
            "play_sp": PlaySPState(self),
            "play_1v1": Play1v1State(self),
        }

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

    def change_state(self, state_name: str, **kwargs) -> None:
        if state_name not in self.states:
            raise KeyError(f"Unknown game state: {state_name!r}")
        if self.active_state is not None:
            self.active_state.on_exit()
        self.track_manager.reset_all_slice_segments()
        self.active_state_name = state_name
        self.active_state = self.states[state_name]
        self.active_state.on_enter(**kwargs)

    def request_quit(self) -> None:
        self.running = False

    def _toggle_fullscreen(self) -> None:
        self.fullscreen = not self.fullscreen
        flags = pygame.SCALED | (pygame.FULLSCREEN if self.fullscreen else 0)
        self.screen = pygame.display.set_mode(
            (config.SCREEN_WIDTH, config.SCREEN_HEIGHT), flags
        )

    def _poll_vision(self, now_s: float) -> bool:
        """Poll latest camera frame & landmark detection. Returns True if a new detection arrived."""
        frame_snap = self._frame_slot.get()
        if frame_snap is not None and frame_snap.seq_id > self._last_frame_seq:
            self._last_frame_seq = frame_snap.seq_id
            if (
                frame_snap.width != self._mapper.cam_width
                or frame_snap.height != self._mapper.cam_height
            ):
                self._mapper = CoverCropMapper(
                    frame_snap.width,
                    frame_snap.height,
                    config.SCREEN_WIDTH,
                    config.SCREEN_HEIGHT,
                )
            ar_surf = self._mapper.frame_to_surface(frame_snap.rgb_frame)
            self._cached_ar_backdrop.blit(ar_surf, (0, 0))
            self._cached_ar_backdrop.blit(self._twilight_overlay, (0, 0))
        elif self._camera_thread is not None and self.camera_status == CameraStatus.DISCONNECTED:
            self._cached_ar_backdrop.fill(Colors.BG_FALLBACK_DARK)

        det_snap = self._landmarks_slot.get()
        if det_snap is not None and det_snap.det_seq > self._last_det_seq:
            self._last_det_seq = det_snap.det_seq
            det_mapper = (
                self._mapper
                if (
                    det_snap.frame_width == self._mapper.cam_width
                    and det_snap.frame_height == self._mapper.cam_height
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
            self.track_manager.update_detections(screen_pts, now_s)
            return True

        self.track_manager.tick(now_s)
        return False

    def _draw_debug_overlay(self) -> None:
        rect = pygame.Rect(config.SCREEN_WIDTH - 420, 20, 396, 36)
        draw_glass_panel(self.screen, rect, border_radius=12, shadow=False)
        fps_text = (
            f"RND {self.clock.get_fps():4.1f}  |  "
            f"CAM {self.camera_fps:4.1f}  |  "
            f"TRK {self.tracker_fps:4.1f} FPS"
        )
        surf = self.fonts.mono_small.render(fps_text, True, Colors.TEXT_PRIMARY)
        self.screen.blit(surf, surf.get_rect(center=rect.center))

    def step(self, dt: float, now_s: float) -> None:
        """Advance one single frame (used by run() and headless integration tests)."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.request_quit()
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F11:
                    self._toggle_fullscreen()
                elif event.key == pygame.K_F3:
                    self.show_debug_fps = not self.show_debug_fps
                elif event.key == pygame.K_m:
                    self.audio.toggle_mute()
                elif self.active_state is not None:
                    self.active_state.handle_event(event)
            elif self.active_state is not None:
                self.active_state.handle_event(event)

        if not self.running:
            return

        has_new_det = self._poll_vision(now_s)
        if self.active_state is not None:
            self.active_state.update(dt, now_s, has_new_det)
        self.track_manager.advance_all_slice_segments()

        if not self.running:
            return

        self.screen.blit(self._cached_ar_backdrop, (0, 0))
        self._effects_surf.fill((0, 0, 0, 0))
        if self.active_state is not None:
            self.active_state.render(self.screen, self._effects_surf, now_s)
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
                dt = min(self.clock.tick(config.TARGET_FPS) / 1000.0, config.MAX_DT)
                now_s = time.perf_counter()
                self.step(dt, now_s)
        finally:
            self.shutdown()
        return 0
