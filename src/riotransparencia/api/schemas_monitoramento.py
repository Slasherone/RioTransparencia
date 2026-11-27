"""Modelos Pydantic do monitoramento e da Central de Inteligência (Fase 7)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

TipoFavorito = Literal["matricula", "orgao"]
StatusAlerta = Literal["novo", "lido", "arquivado"]
Severidade = Literal["info", "atencao", "alta"]


class _ModeloMonitoramento(BaseModel):
    model_config = ConfigDict(extra="forbid")


class FavoritoCreate(_ModeloMonitoramento):
    tipo: TipoFavorito
    alvo: str = Field(min_length=1, max_length=64)
    rotulo: str | None = Field(default=None, max_length=120)


class FavoritoItem(_ModeloMonitoramento):
    id: int
    tipo: TipoFavorito
    alvo: str
    rotulo: str | None = None
    created_at: str


class FavoritosResponse(_ModeloMonitoramento):
    total: int
    itens: list[FavoritoItem]
    avisos: list[str] = Field(default_factory=list)


class IndividualItem(_ModeloMonitoramento):
    favorito_id: int
    tipo: TipoFavorito
    alvo: str
    rotulo: str | None = None
    competencia: str | None = None
    registros: int = 0
    valor_bruto: str | None = None
    valor_liquido: str | None = None
    variacao_pct: float | None = None
    disponivel: bool = True
    aviso: str | None = None


class IndividualResponse(_ModeloMonitoramento):
    itens: list[IndividualItem]
    avisos: list[str] = Field(default_factory=list)


class FalhaColetaItem(_ModeloMonitoramento):
    id: int
    started_at: str
    http_status: int | None = None
    erro: str | None = None


class FalhaEtlItem(_ModeloMonitoramento):
    competencia: str
    status: str
    created_at: str
    motivo: str | None = None


class QualidadeFonteItem(_ModeloMonitoramento):
    competencia: str
    integrity_ok: bool | None = None
    rows: int | None = None
    aviso: str | None = None


class FonteResponse(_ModeloMonitoramento):
    competencia_minima: str | None = None
    competencia_maxima: str | None = None
    competencias_total: int
    meses_ausentes: list[str] = Field(default_factory=list)
    falhas_coleta: list[FalhaColetaItem] = Field(default_factory=list)
    falhas_etl: list[FalhaEtlItem] = Field(default_factory=list)
    qualidade: list[QualidadeFonteItem] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


class InstitucionalItem(_ModeloMonitoramento):
    orgao_id: str
    orgao: str
    area: str
    registros_atual: int
    soma_bruta_atual: str
    registros_anterior: int
    soma_bruta_anterior: str
    variacao_pct: float | None = None
    participacao_atual: float = 0.0


class InstitucionalResponse(_ModeloMonitoramento):
    competencia: str
    competencia_anterior: str | None = None
    registros_atual: int
    registros_anterior: int
    soma_bruta_atual: str
    soma_bruta_anterior: str
    variacao_pct: float | None = None
    itens: list[InstitucionalItem]
    avisos: list[str] = Field(default_factory=list)


class RegraItem(_ModeloMonitoramento):
    chave: str
    nome: str
    descricao: str | None = None
    ativo: bool
    parametros: dict[str, Any]
    versao: int
    created_at: str
    updated_at: str


class RegrasResponse(_ModeloMonitoramento):
    itens: list[RegraItem]


class RegraUpdate(_ModeloMonitoramento):
    ativo: bool | None = None
    parametros: dict[str, Any] | None = None


class RegraHistoricoItem(_ModeloMonitoramento):
    id: int
    chave: str
    versao: int
    ativo: bool
    parametros: dict[str, Any]
    created_at: str


class RegraHistoricoResponse(_ModeloMonitoramento):
    chave: str
    itens: list[RegraHistoricoItem]


class AlertaItem(_ModeloMonitoramento):
    id: int
    regra_chave: str
    regra_versao: int
    tipo: str
    competencia: str | None = None
    alvo: str | None = None
    titulo: str
    detalhe: str | None = None
    criterio: str | None = None
    valor_observado: str | None = None
    referencia: str | None = None
    severidade: Severidade
    status: StatusAlerta
    created_at: str
    updated_at: str


class AlertasResponse(_ModeloMonitoramento):
    total: int
    itens: list[AlertaItem]
    limit: int
    offset: int
    avisos: list[str] = Field(default_factory=list)


class AlertaUpdate(_ModeloMonitoramento):
    status: StatusAlerta


class AvaliacaoResponse(_ModeloMonitoramento):
    competencia: str
    gerados: int
    avaliados: int
    regras_ativas: list[str]
    avisos: list[str] = Field(default_factory=list)


class CentralFinding(_ModeloMonitoramento):
    id: str
    tipo: str
    titulo: str
    descricao: str
    competencia: str | None = None
    alvo: str | None = None
    criterio: str
    valor_observado: str | None = None
    referencia: str | None = None
    confianca: Literal["alta", "media", "baixa"]
    limitacoes: list[str] = Field(default_factory=list)
    hipoteses: list[str] = Field(default_factory=list)
    acao: Literal["criar_investigacao"] = "criar_investigacao"
    parametros: dict[str, Any] = Field(default_factory=dict)


class CentralResponse(_ModeloMonitoramento):
    competencia: str
    gerado_em: str
    achados: list[CentralFinding]
    avisos: list[str] = Field(default_factory=list)


__all__ = [
    "AlertaItem",
    "AlertaUpdate",
    "AlertasResponse",
    "AvaliacaoResponse",
    "CentralFinding",
    "CentralResponse",
    "FalhaColetaItem",
    "FalhaEtlItem",
    "FavoritoCreate",
    "FavoritoItem",
    "FavoritosResponse",
    "FonteResponse",
    "IndividualItem",
    "IndividualResponse",
    "InstitucionalItem",
    "InstitucionalResponse",
    "QualidadeFonteItem",
    "RegraHistoricoItem",
    "RegraHistoricoResponse",
    "RegraItem",
    "RegraUpdate",
    "RegrasResponse",
    "Severidade",
    "StatusAlerta",
    "TipoFavorito",
]
