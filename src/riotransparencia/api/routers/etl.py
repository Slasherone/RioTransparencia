"""Rotas de auditoria do ETL (somente leitura)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from riotransparencia.api.deps import get_etl_auditoria_service
from riotransparencia.api.errors import RecursoNaoEncontrado
from riotransparencia.api.schemas_qualidade import (
    EtlAuditoriaResponse,
    EtlRunDetalheResponse,
)
from riotransparencia.api.services.etl_audit import EtlAuditoriaService

router = APIRouter(prefix="/etl", tags=["etl"])

ServiceDep = Annotated[EtlAuditoriaService, Depends(get_etl_auditoria_service)]


@router.get("/auditoria", response_model=EtlAuditoriaResponse)
def listar_runs(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> EtlAuditoriaResponse:
    """Lista execuções do ETL, da mais recente para a mais antiga."""
    return service.listar_runs(limit=limit, offset=offset)


@router.get("/auditoria/{run_id}", response_model=EtlRunDetalheResponse)
def obter_run(run_id: str, service: ServiceDep) -> EtlRunDetalheResponse:
    """Detalhe de um run: competências processadas e conferência da publicação."""
    detalhe = service.obter_run(run_id)
    if detalhe is None:
        raise RecursoNaoEncontrado(f"run de ETL não encontrado: {run_id}")
    return detalhe
