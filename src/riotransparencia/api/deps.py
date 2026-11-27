"""Dependências FastAPI (injeção do serviço de metadados por aplicação)."""

from __future__ import annotations

from typing import cast

from fastapi import Request

from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.configuracoes import ConfiguracoesService
from riotransparencia.api.services.investigacoes import InvestigacoesService
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.api.services.monitoramento import MonitoramentoService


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
