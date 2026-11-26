"""Rotas de competências: listagem, detalhe e resumo da base."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from riotransparencia.api.deps import get_metadata_service
from riotransparencia.api.errors import RecursoNaoEncontrado
from riotransparencia.api.schemas import (
    BaseResumoResponse,
    CompetenciaDetalhe,
    CompetenciasResponse,
)
from riotransparencia.api.services.metadata import MetadataService

router = APIRouter(tags=["metadados"])

ServiceDep = Annotated[MetadataService, Depends(get_metadata_service)]


@router.get("/competencias", response_model=CompetenciasResponse)
def listar_competencias(service: ServiceDep) -> CompetenciasResponse:
    """Lista as competências conhecidas com metadados agregados de coleta."""
    return service.listar_competencias()


@router.get("/competencias/{competencia}", response_model=CompetenciaDetalhe)
def detalhar_competencia(
    competencia: Annotated[
        str,
        Path(pattern=r"^\d{6}$", description="Competência no formato AAAAMM."),
    ],
    service: ServiceDep,
) -> CompetenciaDetalhe:
    """Detalha uma competência; 404 se ela não existir na base local."""
    detalhe = service.obter_competencia(competencia)
    if detalhe is None:
        raise RecursoNaoEncontrado(
            f"Competência {competencia} não encontrada.", campo="competencia"
        )
    return detalhe


@router.get("/base/resumo", response_model=BaseResumoResponse)
def resumo_base(service: ServiceDep) -> BaseResumoResponse:
    """Agregados da base: período, bytes em disco, registros e qualidade."""
    return service.base_resumo()
