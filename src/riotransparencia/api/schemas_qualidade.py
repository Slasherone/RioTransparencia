"""Modelos Pydantic da Fase 8: qualidade completa, auditoria ETL, dicionário e linhagem.

Os modelos aqui expõem apenas metadados agregados, nomes de campos e caminhos
relativos ao diretório de dados. Nenhum nome, matrícula ou valor individual é
modelado. A porta detalhada continua restrita a ``RankingItem``/``PerfilResponse``
(D023).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StatusIndicador = Literal["avaliado", "parcial", "nao_avaliavel"]
StatusEtapa = Literal["presente", "ausente", "nao_aplicavel", "divergente"]


class _Modelo(BaseModel):
    """Base fechada (``extra='forbid'``) para contratos explícitos."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- indicadores
class IndicadorAvaliado(_Modelo):
    """Indicador do registro com o valor avaliado no estado atual da base."""

    id: str
    versao: int
    titulo: str
    definicao: str
    nivel: str
    categoria: str
    unidade: str
    formula: str
    status: StatusIndicador
    taxa: float | None = None
    contagem: int | None = None
    referencia: str | None = None
    detalhe: str | None = None
    limitacoes: list[str] = Field(default_factory=list)


class ColunaQualidade(_Modelo):
    """Qualidade agregada de uma coluna, sem expor valores."""

    campo: str
    tipo_inferido: str | None = None
    competencias_avaliadas: int = 0
    completude: float | None = None
    unicidade_media: float | None = None
    padrao_dominante: str | None = None
    limitacoes: list[str] = Field(default_factory=list)


class QualidadeCompletaResponse(_Modelo):
    """Resposta estendida de qualidade (compatível com ``/api/qualidade``)."""

    resumo_global: dict
    missing_por_coluna: list[dict] = Field(default_factory=list)
    competencias: list[dict] = Field(default_factory=list)
    competencias_sem_inspecao: list[str] = Field(default_factory=list)
    indicadores: list[IndicadorAvaliado] = Field(default_factory=list)
    colunas: list[ColunaQualidade] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- ETL
class EtlRunItem(_Modelo):
    """Uma execução do ETL registrada no SQLite operacional."""

    id: int
    run_id: str
    started_at: str | None = None
    finished_at: str | None = None
    status: str
    etl_version: str | None = None
    layout_version: int | None = None
    staging_schema_version: int | None = None
    conjuntos_version: str | None = None
    competencias_total: int = 0
    competencias_ok: int = 0
    competencias_unchanged: int = 0
    competencias_falhas: int = 0
    duration_ms: int | None = None
    error: str | None = None


class EtlCompetenciaItem(_Modelo):
    """Resultado do ETL para uma competência em um run."""

    competencia: str
    status: str
    build_run_id: str | None = None
    fingerprint: str | None = None
    arquivo_sha256: str | None = None
    rows: int | None = None
    duplicate_groups: int | None = None
    duplicate_extra_rows: int | None = None
    keys_multiple: int | None = None
    parquet_path: str | None = None
    manifest_path: str | None = None
    duration_ms: int | None = None
    motivo_falha: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class PublicacaoItem(_Modelo):
    """Conferência entre o ponteiro publicado e o registro SQLite."""

    competencia: str
    publicado_run: str | None = None
    publicado_sha256: str | None = None
    sqlite_run: str | None = None
    sqlite_sha256: str | None = None
    consistente: bool | None = None


class EtlAuditoriaResponse(_Modelo):
    """Lista paginada de runs do ETL."""

    total: int
    limit: int
    offset: int
    runs: list[EtlRunItem] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


class EtlRunDetalheResponse(_Modelo):
    """Detalhe de um run: competências e conferência de publicação."""

    run: EtlRunItem
    competencias: list[EtlCompetenciaItem] = Field(default_factory=list)
    publicacao: list[PublicacaoItem] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- dicionário
class CampoDicionario(_Modelo):
    """Um campo do dicionário de dados."""

    campo: str
    rotulo: str
    camada: Literal["fonte", "staging", "fato", "semantico"]
    tipo: str
    origem: str
    transformacoes: list[str] = Field(default_factory=list)
    limitacoes: list[str] = Field(default_factory=list)
    sensivel: bool = False
    obrigatorio: bool = True


class DicionarioResponse(_Modelo):
    """Dicionário de dados versionado, derivado do modelo real."""

    versao: int
    fonte: str
    campos: list[CampoDicionario] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- linhagem
class EtapaLinhagem(_Modelo):
    """Uma etapa da cadeia de linhagem."""

    ordem: int
    etapa: str
    status: StatusEtapa
    caminho: str | None = None
    sha256: str | None = None
    tamanho_bytes: int | None = None
    detalhe: str | None = None


class LinhagemResponse(_Modelo):
    """Cadeia fonte → arquivo → inspeção → staging → build → publicação."""

    competencia: str
    etapas: list[EtapaLinhagem] = Field(default_factory=list)
    indicadores: list[str] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------- registro
class IndicadorRegistroItem(_Modelo):
    """Item do registro versionado de indicadores."""

    id: str
    versao: int
    chave: str
    titulo: str
    descricao: str
    nivel: str
    categoria: str
    unidade: str
    formula: str
    conjunto: str | None = None
    politica_duplicidade: str
    tratamento_ipca: str
    limitacoes: list[str] = Field(default_factory=list)
    fonte: str
    rotas: list[str] = Field(default_factory=list)


class IndicadoresResponse(_Modelo):
    """Registro completo de indicadores."""

    registro: dict
    total: int
    indicadores: list[IndicadorRegistroItem] = Field(default_factory=list)
