"""Rotas do registro versionado de indicadores."""

from __future__ import annotations

from fastapi import APIRouter

from riotransparencia.analytics import indicators
from riotransparencia.api.errors import RecursoNaoEncontrado
from riotransparencia.api.schemas_qualidade import (
    IndicadoresResponse,
    IndicadorRegistroItem,
)

router = APIRouter(tags=["indicadores"])


def _item(spec: indicators.IndicadorSpec) -> IndicadorRegistroItem:
    dados = spec.como_dict()
    return IndicadorRegistroItem(**dados)


@router.get("/indicadores", response_model=IndicadoresResponse)
def listar_indicadores() -> IndicadoresResponse:
    """Registro completo, com versão, fórmula, conjunto e limitações."""
    return IndicadoresResponse(
        registro={"id": indicators.REGISTRO_ID, "versao": indicators.REGISTRO_VERSAO},
        total=len(indicators.listar()),
        indicadores=[_item(spec) for spec in indicators.listar()],
    )


@router.get("/indicadores/{indicador_id}", response_model=IndicadorRegistroItem)
def obter_indicador(indicador_id: str) -> IndicadorRegistroItem:
    """Metodologia de um indicador (aceita ``id`` ou ``id@versao``)."""
    spec = indicators.obter(indicador_id)
    if spec is None:
        raise RecursoNaoEncontrado(f"indicador não encontrado: {indicador_id}")
    return _item(spec)
