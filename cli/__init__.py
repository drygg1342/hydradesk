"""HydraDesk Control CLI package (hydractl)."""

from __future__ import annotations

__all__ = ["APP_VERSION", "main"]

APP_VERSION = "1.0.0"


def main(argv: list[str] | None = None) -> int:
    from cli.hydractl import main as _main

    return _main(argv)
