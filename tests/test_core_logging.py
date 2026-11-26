"""Testes do logging: console, arquivo rotativo e tolerância a arquivo em uso."""

from __future__ import annotations

import logging

from riotransparencia.core.logging import SafeRotatingFileHandler, setup_logging


def _reset_root() -> None:
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    if hasattr(root, "_rio_configured"):
        delattr(root, "_rio_configured")


def test_setup_logging_escreve_arquivo(tmp_path):
    _reset_root()
    try:
        setup_logging("INFO", tmp_path, console=False)
        logging.getLogger("teste.rio").info("mensagem de teste")
        for handler in logging.getLogger().handlers:
            handler.flush()
        conteudo = (tmp_path / "app.log").read_text(encoding="utf-8")
        assert "mensagem de teste" in conteudo
    finally:
        _reset_root()


def test_setup_logging_e_idempotente(tmp_path):
    _reset_root()
    try:
        setup_logging("INFO", tmp_path, console=False)
        antes = len(logging.getLogger().handlers)
        setup_logging("DEBUG", tmp_path, console=False)
        assert len(logging.getLogger().handlers) == antes
    finally:
        _reset_root()


def test_rotacao_com_arquivo_em_uso_nao_propaga_erro(tmp_path, monkeypatch):
    """Windows: outro processo segura o app.log; a rotação falha sem quebrar o log."""
    _reset_root()
    try:
        setup_logging("INFO", tmp_path, console=False)
        handler = next(
            h for h in logging.getLogger().handlers if isinstance(h, SafeRotatingFileHandler)
        )

        def rollover_falho(self):  # simula PermissionError do Windows
            raise PermissionError("arquivo em uso por outro processo")

        monkeypatch.setattr(
            "logging.handlers.RotatingFileHandler.doRollover", rollover_falho
        )
        handler.doRollover()  # não deve levantar
        logging.getLogger("teste.rio").info("depois da falha de rotacao")
        handler.flush()
        assert "depois da falha de rotacao" in (tmp_path / "app.log").read_text(encoding="utf-8")
    finally:
        _reset_root()
