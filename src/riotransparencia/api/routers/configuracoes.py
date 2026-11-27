"""Rotas de configurações operacionais versionadas (leitura e escrita local).

A escrita é limitada a parâmetros analíticos (faixas), nunca a dados da folha,
evidências ou conclusões. Toda alteração incrementa a versão no SQLite.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from riotransparencia.api.deps import get_configuracoes_service
from riotransparencia.api.schemas import ConfigFaixasRequest, ConfigFaixasResponse
from riotransparencia.api.services.configuracoes import ConfiguracoesService

router = APIRouter(prefix="/configuracoes", tags=["configuracoes"])

ServiceDep = Annotated[ConfiguracoesService, Depends(get_configuracoes_service)]


@router.get("/faixas", response_model=ConfigFaixasResponse)
def obter_faixas(service: ServiceDep) -> ConfigFaixasResponse:
    """Faixas analíticas vigentes; devolve o padrão quando nunca configuradas."""
    return service.obter_faixas()


@router.put("/faixas", response_model=ConfigFaixasResponse)
def salvar_faixas(payload: ConfigFaixasRequest, service: ServiceDep) -> ConfigFaixasResponse:
    """Substitui as faixas, valida ordem crescente e incrementa a versão."""
    return service.salvar_faixas(payload.faixas)
