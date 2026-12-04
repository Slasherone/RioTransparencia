"""Rota de qualidade agregada por competência e indicadores (Fase 8)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from riotransparencia.api.deps import get_qualidade_service
from riotransparencia.api.schemas import QualidadeResponse
from riotransparencia.api.services.qualidade import QualidadeService

router = APIRouter(tags=["metadados"])

ServiceDep = Annotated[QualidadeService, Depends(get_qualidade_service)]


@router.get("/qualidade", response_model=QualidadeResponse)
def obter_qualidade(service: ServiceDep) -> QualidadeResponse:
    """Qualidade agregada, indicadores avaliados e visão por coluna."""
    return service.completa()
