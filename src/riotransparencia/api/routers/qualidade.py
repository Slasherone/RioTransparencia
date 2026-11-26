"""Rota de qualidade agregada por competência."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from riotransparencia.api.deps import get_metadata_service
from riotransparencia.api.schemas import QualidadeResponse
from riotransparencia.api.services.metadata import MetadataService

router = APIRouter(tags=["metadados"])

ServiceDep = Annotated[MetadataService, Depends(get_metadata_service)]


@router.get("/qualidade", response_model=QualidadeResponse)
def obter_qualidade(service: ServiceDep) -> QualidadeResponse:
    """Qualidade agregada: linhas, ausentes, duplicidades e checagens."""
    return service.qualidade()
