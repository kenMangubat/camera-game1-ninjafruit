"""Orchard Blade — Application Entrypoint."""
from __future__ import annotations

from src.app import GameApp


def main() -> int:
    app = GameApp()
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
