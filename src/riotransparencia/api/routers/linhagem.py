"""Rota de linhagem por competência."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from riotransparencia.api.deps import get_linhagem_service
from riotransparencia.api.schemas_qualidade import LinhagemResponse
from riotransparencia.api.services.linhagem import LinhagemService

router = APIRouter(tags=["linhagem"])

ServiceDep = Annotated[LinhagemService, Depends(get_linhagem_service)]


@router.get("/linhagem", response_model=LinhagemResponse)
def obter_linhagem(
    service: ServiceDep,
    competencia: Annotated[
        str, Query(pattern=r"^\d{6}$", description="Competência no formato AAAAMM.")
    ],
) -> LinhagemResponse:
    """Cadeia fonte → bruto → inspeção → staging → build → publicação → SQLite."""
    return service.obter(competencia)
