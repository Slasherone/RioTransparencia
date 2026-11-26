"""Logging com console + arquivo rotativo em ``data/logs/app.log``."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: str = "INFO", logs_dir: Path | None = None) -> None:
    """Configura o logging raiz uma única vez (idempotente)."""
    root = logging.getLogger()
    if getattr(root, "_rio_configured", False):
        return

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if logs_dir is not None:
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            logs_dir / "app.log",
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handlers.append(file_handler)

    for handler in handlers:
        handler.setFormatter(logging.Formatter(_FORMAT))
        root.addHandler(handler)

    root.setLevel(level.upper())
    root._rio_configured = True  # type: ignore[attr-defined]
