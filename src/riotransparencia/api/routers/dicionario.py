"""Rota do dicionário de dados versionado."""

from __future__ import annotations

from fastapi import APIRouter

from riotransparencia.api.dicionario import dicionario
from riotransparencia.api.schemas_qualidade import DicionarioResponse

router = APIRouter(tags=["dicionario"])


@router.get("/dicionario", response_model=DicionarioResponse)
def obter_dicionario() -> DicionarioResponse:
    """Campos da fonte, staging, fato e camada semântica, com limitações."""
    return dicionario()
