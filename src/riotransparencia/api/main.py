"""Aplicação FastAPI do Rio Transparência (execução local em 127.0.0.1)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from riotransparencia import APP_NAME, APP_VERSION
from riotransparencia.api.errors import registrar_handlers
from riotransparencia.api.routers import (
    analytics,
    atualizacoes,
    competencias,
    configuracoes,
    copilot,
    dicionario,
    etl,
    exportacoes,
    indicadores,
    investigacoes,
    linhagem,
    monitoramento,
    qualidade,
)
from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.configuracoes import ConfiguracoesService
from riotransparencia.api.services.etl_audit import EtlAuditoriaService
from riotransparencia.api.services.exportacoes import ExportacoesService
from riotransparencia.api.services.investigacoes import InvestigacoesService
from riotransparencia.api.services.linhagem import LinhagemService
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.api.services.monitoramento import MonitoramentoService
from riotransparencia.api.services.qualidade import QualidadeService
from riotransparencia.copilot.config import CopilotConfigService
from riotransparencia.copilot.service import CopilotService
from riotransparencia.core.config import Settings, get_settings
from riotransparencia.core.logging import setup_logging

#: Rotas D023 (porta detalhada) que devolvem valores individuais: nunca cachear.
_DETAIL_PATHS = (
    "/api/analytics/perfil",
    "/api/analytics/comparacao",
    "/api/analytics/timeline",
    "/api/analytics/ranking",
    "/api/analytics/concentracao/registros",
    "/api/analytics/supersalarios/registros",
    "/api/analytics/anomalias/registros",
    "/api/investigacoes",
    "/api/monitoramento",
    "/api/copilot",
    "/api/exportacoes",
)


def web_dir() -> Path:
    """Diretório do frontend estático (``web/`` na raiz do repositório)."""
    return Path(__file__).resolve().parents[3] / "web"


def create_app(settings: Settings | None = None) -> FastAPI:
    """Fábrica da aplicação (permite injeção de settings nos testes)."""
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.logs_dir)
    settings.ensure_dirs()

    service = MetadataService(settings)
    analytics_service = AnalyticsService(settings)
    configuracoes_service = ConfiguracoesService(settings)
    investigacoes_service = InvestigacoesService(settings)
    monitoramento_service = MonitoramentoService(
        settings, analytics_service, service
    )
    qualidade_service = QualidadeService(settings, service)
    etl_auditoria_service = EtlAuditoriaService(settings)
    linhagem_service = LinhagemService(settings)
    copilot_service = CopilotService(
        settings,
        CopilotConfigService(settings),
        analytics_service,
        qualidade_service,
        monitoramento_service,
        service,
    )
    exportacoes_service = ExportacoesService(
        settings, analytics_service, qualidade_service, etl_auditoria_service
    )

    app = FastAPI(title=APP_NAME, version=APP_VERSION)
    app.state.metadata_service = service
    app.state.analytics_service = analytics_service
    app.state.configuracoes_service = configuracoes_service
    app.state.investigacoes_service = investigacoes_service
    app.state.monitoramento_service = monitoramento_service
    app.state.qualidade_service = qualidade_service
    app.state.etl_auditoria_service = etl_auditoria_service
    app.state.linhagem_service = linhagem_service
    app.state.copilot_service = copilot_service
    app.state.exportacoes_service = exportacoes_service
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            f"http://localhost:{settings.port}",
            f"http://127.0.0.1:{settings.port}",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    registrar_handlers(app)

    @app.middleware("http")
    async def _no_store_detalhado(request: Request, call_next):
        """Impede cache HTTP de respostas com valores individuais (D023)."""
        response = await call_next(request)
        if any(request.url.path.startswith(prefix) for prefix in _DETAIL_PATHS):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health() -> dict:
        """Verificação simples de que o serviço está de pé."""
        return {
            "status": "ok",
            "app": APP_NAME,
            "version": APP_VERSION,
            "server_time": datetime.now(UTC).isoformat(),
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
            **service.status_resumo(),
        }

    app.include_router(competencias.router, prefix="/api")
    app.include_router(atualizacoes.router, prefix="/api")
    app.include_router(qualidade.router, prefix="/api")
    app.include_router(analytics.router, prefix="/api")
    app.include_router(configuracoes.router, prefix="/api")
    app.include_router(investigacoes.router, prefix="/api")
    app.include_router(monitoramento.router, prefix="/api")
    app.include_router(etl.router, prefix="/api")
    app.include_router(dicionario.router, prefix="/api")
    app.include_router(linhagem.router, prefix="/api")
    app.include_router(indicadores.router, prefix="/api")
    app.include_router(copilot.router, prefix="/api")
    app.include_router(exportacoes.router, prefix="/api")

    # Frontend estático servido pela própria API (mesma origem, sem CORS).
    # O mount fica por último para que /api/* sempre tenha precedência.
    frontend = web_dir()
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="web")

    return app


app = create_app()
