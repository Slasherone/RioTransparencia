"""Rota do histórico paginado de coletas."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from riotransparencia.api.deps import get_metadata_service
from riotransparencia.api.schemas import AtualizacoesResponse
from riotransparencia.api.services.metadata import MetadataService

router = APIRouter(tags=["metadados"])

ServiceDep = Annotated[MetadataService, Depends(get_metadata_service)]


@router.get("/atualizacoes", response_model=AtualizacoesResponse)
def listar_atualizacoes(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=200, description="Tamanho da página (1..200).")] = 50,
    offset: Annotated[int, Query(ge=0, description="Deslocamento a partir do mais recente.")] = 0,
) -> AtualizacoesResponse:
    """Histórico de tentativas de coleta, do mais recente para o mais antigo."""
    return service.listar_atualizacoes(limit=limit, offset=offset)
