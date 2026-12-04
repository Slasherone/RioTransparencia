"""Dependências FastAPI (injeção do serviço de metadados por aplicação)."""

from __future__ import annotations

from typing import cast

from fastapi import Request

from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.configuracoes import ConfiguracoesService
from riotransparencia.api.services.etl_audit import EtlAuditoriaService
from riotransparencia.api.services.exportacoes import ExportacoesService
from riotransparencia.api.services.investigacoes import InvestigacoesService
from riotransparencia.api.services.linhagem import LinhagemService
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.api.services.monitoramento import MonitoramentoService
from riotransparencia.api.services.qualidade import QualidadeService
from riotransparencia.copilot.service import CopilotService


def get_metadata_service(request: Request) -> MetadataService:
    """Recupera o serviço criado em ``create_app`` (sem estado global mutável)."""
    return cast(MetadataService, request.app.state.metadata_service)


def get_analytics_service(request: Request) -> AnalyticsService:
    """Serviço analítico compartilhado da aplicação (cache de 30 s por rota)."""
    return cast(AnalyticsService, request.app.state.analytics_service)


def get_configuracoes_service(request: Request) -> ConfiguracoesService:
    """Serviço de configurações operacionais (SQLite, escrita validada)."""
    return cast(ConfiguracoesService, request.app.state.configuracoes_service)


def get_investigacoes_service(request: Request) -> InvestigacoesService:
    """Serviço de investigações (SQLite operacional, uso local)."""
    return cast(InvestigacoesService, request.app.state.investigacoes_service)


def get_monitoramento_service(request: Request) -> MonitoramentoService:
    """Serviço de monitoramento/alertas/Central (SQLite + analytics local)."""
    return cast(MonitoramentoService, request.app.state.monitoramento_service)


def get_qualidade_service(request: Request) -> QualidadeService:
    """Serviço de qualidade completa (inspeções + metadados + DuckDB)."""
    return cast(QualidadeService, request.app.state.qualidade_service)


def get_etl_auditoria_service(request: Request) -> EtlAuditoriaService:
    """Serviço de auditoria do ETL (SQLite + ponteiro publicado)."""
    return cast(EtlAuditoriaService, request.app.state.etl_auditoria_service)


def get_linhagem_service(request: Request) -> LinhagemService:
    """Serviço de linhagem por competência."""
    return cast(LinhagemService, request.app.state.linhagem_service)


def get_copilot_service(request: Request) -> CopilotService:
    """Rio Copilot local (opcional; desligado por padrão)."""
    return cast(CopilotService, request.app.state.copilot_service)


def get_exportacoes_service(request: Request) -> ExportacoesService:
    """Exportações agregadas (CSV/XLSX/PDF)."""
    return cast(ExportacoesService, request.app.state.exportacoes_service)
