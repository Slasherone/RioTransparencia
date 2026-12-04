"""Rotas do Rio Copilot local (opcional, desligado por padrão)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from riotransparencia.api.deps import get_copilot_service
from riotransparencia.api.schemas_copilot import (
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotConfigRequest,
    CopilotConfigResponse,
    CopilotStatusResponse,
    FerramentaInfo,
)
from riotransparencia.copilot.service import CopilotService
from riotransparencia.copilot.tools import TOOL_SPECS

router = APIRouter(prefix="/copilot", tags=["copilot"])

ServiceDep = Annotated[CopilotService, Depends(get_copilot_service)]


@router.get("/status", response_model=CopilotStatusResponse)
def status(service: ServiceDep) -> CopilotStatusResponse:
    """Estado do Copilot; não faz chamada de rede."""
    return CopilotStatusResponse(**service.status())


@router.get("/config", response_model=CopilotConfigResponse)
def obter_config(service: ServiceDep) -> CopilotConfigResponse:
    """Configuração vigente, sem o segredo."""
    return CopilotConfigResponse(**service.obter_config())


@router.put("/config", response_model=CopilotConfigResponse)
def salvar_config(
    payload: CopilotConfigRequest, service: ServiceDep
) -> CopilotConfigResponse:
    """Valida e grava a configuração; incrementa a versão no SQLite."""
    return CopilotConfigResponse(**service.configurar(payload.model_dump()))


@router.get("/ferramentas", response_model=list[FerramentaInfo])
def listar_ferramentas() -> list[FerramentaInfo]:
    """Catálogo fechado de ferramentas de leitura agregada."""
    return [
        FerramentaInfo(
            nome=spec["function"]["name"],
            descricao=spec["function"]["description"],
            parametros=spec["function"].get("parameters", {}),
        )
        for spec in TOOL_SPECS
    ]


@router.post("/chat", response_model=CopilotChatResponse)
async def conversar(
    payload: CopilotChatRequest, service: ServiceDep
) -> CopilotChatResponse:
    """Executa o laço de ferramentas controladas e devolve a resposta."""
    resultado = await service.chat(
        mensagem=payload.mensagem,
        historico=[item.model_dump() for item in payload.historico],
        competencia=payload.competencia,
        conjunto=payload.conjunto,
    )
    return CopilotChatResponse(**resultado)
