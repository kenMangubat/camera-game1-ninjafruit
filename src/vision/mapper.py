"""Cover-crop transform from camera frame / normalized landmarks to 1280x720. See ARCHITECTURE.md 6.1. (Task 1)"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class CoverCropMapper:
    """Maps both camera frames and MediaPipe normalized landmarks using identical center-cover crop math."""

    cam_width: int
    cam_height: int
    screen_width: int = 1280
    screen_height: int = 720

    @property
    def scale(self) -> float:
        if self.cam_width <= 0 or self.cam_height <= 0:
            return 1.0
        return max(self.screen_width / self.cam_width, self.screen_height / self.cam_height)

    @property
    def scaled_width(self) -> float:
        return self.cam_width * self.scale

    @property
    def scaled_height(self) -> float:
        return self.cam_height * self.scale

    @property
    def crop_x(self) -> float:
        return (self.scaled_width - self.screen_width) * 0.5

    @property
    def crop_y(self) -> float:
        return (self.scaled_height - self.screen_height) * 0.5

    def map_normalized(self, u: float, v: float) -> tuple[float, float]:
        """Map normalized [0, 1]^2 landmark coordinates from the mirrored camera image to screen pixels."""
        x = u * self.scaled_width - self.crop_x
        y = v * self.scaled_height - self.crop_y
        return (x, y)

    def source_crop_rect(self) -> tuple[int, int, int, int]:
        """Return (x, y, w, h) in source camera pixels corresponding to the visible cover-cropped region."""
        s = self.scale
        src_x = max(0, int(round(self.crop_x / s)))
        src_y = max(0, int(round(self.crop_y / s)))
        src_w = min(self.cam_width - src_x, max(1, int(round(self.screen_width / s))))
        src_h = min(self.cam_height - src_y, max(1, int(round(self.screen_height / s))))
        return (src_x, src_y, src_w, src_h)

    def frame_to_surface(self, rgb_frame: np.ndarray):
        """Convert a C-contiguous HxWx3 uint8 RGB numpy frame to a cover-cropped Pygame Surface."""
        import pygame

        h, w = rgb_frame.shape[:2]
        mapper = (
            self
            if (w == self.cam_width and h == self.cam_height)
            else CoverCropMapper(w, h, self.screen_width, self.screen_height)
        )
        if not rgb_frame.flags["C_CONTIGUOUS"]:
            rgb_frame = np.ascontiguousarray(rgb_frame)
        raw_surf = pygame.image.frombuffer(rgb_frame, (w, h), "RGB")
        src_x, src_y, src_w, src_h = mapper.source_crop_rect()
        cropped = raw_surf.subsurface(pygame.Rect(src_x, src_y, src_w, src_h))
        return pygame.transform.smoothscale(cropped, (self.screen_width, self.screen_height))
