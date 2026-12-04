"""Modelos Pydantic das exportações gerais agregadas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExportacaoRequest(_Modelo):
    """Pedido de exportação de um indicador agregado."""

    indicador: str = Field(min_length=1, max_length=80)
    formato: Literal["csv", "xlsx", "pdf"]
    parametros: dict[str, Any] = Field(default_factory=dict)


class ExportacaoIndicador(_Modelo):
    """Item do catálogo de exportações disponíveis."""

    indicador: str
    titulo: str


class ExportacoesIndicadoresResponse(_Modelo):
    """Catálogo de indicadores exportáveis (somente agregados)."""

    total: int
    indicadores: list[ExportacaoIndicador] = Field(default_factory=list)
