"""BaseState interface: on_enter, on_exit, update, render. (Task 5)"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

import pygame

if TYPE_CHECKING:
    from src.app import GameApp


class BaseState(ABC):
    """Lifecycle contract for top-level application states managed by GameApp."""

    def __init__(self, app: GameApp) -> None:
        self.app = app

    def on_enter(self, **kwargs) -> None:
        """Called whenever GameApp switches into this state."""

    def on_exit(self) -> None:
        """Called right before GameApp leaves this state."""

    def on_display_resize(self) -> None:
        """Called when display resolution / HiDPI scale changes (e.g., F11 toggle)."""

    def handle_event(self, event: pygame.event.Event) -> None:
        """Optional handler for state-specific keyboard/system events."""

    @abstractmethod
    def update(self, dt: float, now_s: float, has_new_det: bool) -> None:
        """Advance state logic for one 60 FPS tick."""

    @abstractmethod
    def render(
        self, screen: pygame.Surface, effects_surf: pygame.Surface, now_s: float
    ) -> None:
        """Draw state visuals, HUD, and topmost finger blade/reticle onto screen."""
