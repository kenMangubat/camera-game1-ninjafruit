"""Orchard Blade — Application Entrypoint."""
from __future__ import annotations

import argparse

from src import config
from src.app import GameApp


def main() -> int:
    parser = argparse.ArgumentParser(description="Orchard Blade")
    parser.add_argument("--train", action="store_true", help="Open the 46-gesture webcam trainer")
    args = parser.parse_args()
    app = GameApp(initial_state="training" if args.train else "menu",
                  start_audio=not args.train,
                  start_fullscreen=config.DEFAULT_FULLSCREEN and not args.train)
    return app.run()


if __name__ == "__main__":
    raise SystemExit(main())
