"""Aplicação FastAPI do Rio Transparência (execução local em 127.0.0.1)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from riotransparencia import APP_NAME, APP_VERSION
from riotransparencia.core.config import Settings, get_settings
from riotransparencia.core.logging import setup_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fábrica da aplicação (permite injeção de settings nos testes)."""
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.logs_dir)
    settings.ensure_dirs()

    app = FastAPI(title=APP_NAME, version=APP_VERSION)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            f"http://localhost:{settings.port}",
            f"http://127.0.0.1:{settings.port}",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict:
        """Verificação simples de que o serviço está de pé."""
        return {
            "status": "ok",
            "app": APP_NAME,
            "version": APP_VERSION,
            "server_time": datetime.now(timezone.utc).isoformat(),
        }

    @app.get("/api/status")
    def status() -> dict:
        """Estado da base local: diretórios, banco operacional e versão."""
        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "data_dir": str(settings.data_dir),
            "dirs_ready": all(d.exists() for d in settings.all_dirs()),
            "db_exists": settings.db_path.exists(),
        }

    return app


app = create_app()
