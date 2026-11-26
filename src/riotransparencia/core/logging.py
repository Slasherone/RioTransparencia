"""Logging com console + arquivo rotativo em ``data/logs/app.log``."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


class SafeRotatingFileHandler(RotatingFileHandler):
    """Rotação tolerante a arquivo em uso por outro processo.

    No Windows, dois processos (API + CLI, ou duas execuções) gravando no mesmo
    ``app.log`` fazem a rotação falhar com ``PermissionError``; o ``logging``
    então imprime um traceback em stderr a cada registro. Aqui a falha de
    rotação é ignorada: o arquivo continua sendo escrito até a próxima tentativa
    que conseguir rotacionar. Nenhum registro é perdido por causa disso.
    """

    def doRollover(self) -> None:  # pragma: no cover - exercitado por teste dedicado
        try:
            super().doRollover()
        except OSError:
            pass


def setup_logging(
    level: str = "INFO",
    logs_dir: Path | None = None,
    *,
    console: bool = True,
    use_stderr: bool = False,
) -> None:
    """Configura o logging raiz uma única vez (idempotente).

    O console escreve em **stdout** por padrão: no Windows PowerShell 5.1, um
    comando nativo que escreve em stderr gera ``NativeCommandError`` e faz a
    sessão terminar com código 1 mesmo quando o processo retornou 0 — o que
    quebraria scripts agendados. ``use_stderr`` permite voltar ao padrão do
    ``logging`` quando o stream precisa ser separado.
    """
    root = logging.getLogger()
    if getattr(root, "_rio_configured", False):
        return

    handlers: list[logging.Handler] = []
    if console:
        handlers.append(logging.StreamHandler(sys.stderr if use_stderr else sys.stdout))
    if logs_dir is not None:
        logs_dir.mkdir(parents=True, exist_ok=True)
        file_handler = SafeRotatingFileHandler(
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
    # Clientes HTTP não precisam registrar cada requisição local em INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    root._rio_configured = True  # type: ignore[attr-defined]
