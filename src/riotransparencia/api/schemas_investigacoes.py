"""Modelos Pydantic do módulo de investigações (Fase 7)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StatusInvestigacao = Literal[
    "nova",
    "em_analise",
    "aguardando_documentacao",
    "aguardando_validacao",
    "concluida",
    "arquivada",
]
PrioridadeInvestigacao = Literal["baixa", "media", "alta", "critica"]
StatusRevalidacao = Literal["ok", "alterado", "ausente", "sem_referencia", "indisponivel"]


class _ModeloInvestigacao(BaseModel):
    model_config = ConfigDict(extra="forbid")


class InvestigacaoResumo(_ModeloInvestigacao):
    """Item da listagem de investigações."""

    id: int
    titulo: str
    assunto: str
    categoria: str
    prioridade: PrioridadeInvestigacao
    status: StatusInvestigacao
    responsavel: str | None = None
    created_at: str
    updated_at: str
    n_evidencias: int = 0
    n_comentarios: int = 0
    revalidacao_pendente: bool = False


class ResumoInvestigacoes(_ModeloInvestigacao):
    """Contagens por status para o painel de investigações."""

    total: int
    por_status: dict[str, int] = Field(default_factory=dict)


class InvestigacoesListaResponse(_ModeloInvestigacao):
    """``GET /api/investigacoes``."""

    total: int
    itens: list[InvestigacaoResumo]
    resumo: ResumoInvestigacoes
    limit: int
    offset: int
    avisos: list[str] = Field(default_factory=list)


class EvidenciaItem(_ModeloInvestigacao):
    """Referência de evidência, sem copiar a linha da folha."""

    id: int
    investigacao_id: int
    titulo: str
    competencia: str | None = None
    arquivo_sha256: str | None = None
    source_line: int | None = None
    etl_run_id: str | None = None
    criterio: str | None = None
    resultado: str | None = None
    valor_observado: str | None = None
    coletado_em: str | None = None
    base_versao: str | None = None
    revalidado_em: str | None = None
    revalidado_sha256: str | None = None
    created_at: str
    status_revalidacao: StatusRevalidacao = "sem_referencia"
    sha_atual: str | None = None


class ComentarioItem(_ModeloInvestigacao):
    id: int
    investigacao_id: int
    autor: str | None = None
    texto: str
    created_at: str


class DocumentoItem(_ModeloInvestigacao):
    id: int
    investigacao_id: int
    titulo: str
    caminho: str
    sha256: str | None = None
    descricao: str | None = None
    created_at: str


class HistoricoItem(_ModeloInvestigacao):
    id: int
    investigacao_id: int
    campo: str
    valor_anterior: str | None = None
    valor_novo: str | None = None
    autor: str | None = None
    detalhe: str | None = None
    created_at: str


class InvestigacaoDetalhe(_ModeloInvestigacao):
    """``GET /api/investigacoes/{id}`` — trabalho humano + referências."""

    id: int
    titulo: str
    assunto: str
    categoria: str
    prioridade: PrioridadeInvestigacao
    status: StatusInvestigacao
    responsavel: str | None = None
    observacoes: str | None = None
    conclusoes: str | None = None
    created_at: str
    updated_at: str
    archived_at: str | None = None
    evidencias: list[EvidenciaItem] = Field(default_factory=list)
    comentarios: list[ComentarioItem] = Field(default_factory=list)
    documentos: list[DocumentoItem] = Field(default_factory=list)
    historico: list[HistoricoItem] = Field(default_factory=list)
    revalidacao_pendente: bool = False
    n_evidencias_impactadas: int = 0
    formatos_dossie: list[str] = Field(default_factory=lambda: ["html", "csv"])
    avisos: list[str] = Field(default_factory=list)


class InvestigacaoCreate(_ModeloInvestigacao):
    titulo: str = Field(min_length=1, max_length=200)
    assunto: str = Field(default="", max_length=300)
    categoria: str = Field(min_length=1, max_length=80)
    prioridade: PrioridadeInvestigacao = "media"
    status: StatusInvestigacao = "nova"
    responsavel: str | None = Field(default=None, max_length=120)
    observacoes: str | None = Field(default=None, max_length=20000)


class InvestigacaoUpdate(_ModeloInvestigacao):
    titulo: str | None = Field(default=None, min_length=1, max_length=200)
    assunto: str | None = Field(default=None, max_length=300)
    categoria: str | None = Field(default=None, min_length=1, max_length=80)
    prioridade: PrioridadeInvestigacao | None = None
    status: StatusInvestigacao | None = None
    responsavel: str | None = Field(default=None, max_length=120)
    observacoes: str | None = Field(default=None, max_length=20000)
    conclusoes: str | None = Field(default=None, max_length=20000)


class ComentarioCreate(_ModeloInvestigacao):
    texto: str = Field(min_length=1, max_length=5000)
    autor: str | None = Field(default=None, max_length=120)


class EvidenciaCreate(_ModeloInvestigacao):
    titulo: str = Field(min_length=1, max_length=200)
    competencia: str | None = Field(default=None, pattern=r"^\d{6}$")
    arquivo_sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    source_line: int | None = Field(default=None, ge=1)
    etl_run_id: str | None = Field(default=None, max_length=120)
    criterio: str | None = Field(default=None, max_length=4000)
    resultado: str | None = Field(default=None, max_length=4000)
    valor_observado: str | None = Field(default=None, max_length=40)
    coletado_em: str | None = Field(default=None, max_length=40)
    base_versao: str | None = Field(default=None, max_length=120)


class DocumentoCreate(_ModeloInvestigacao):
    titulo: str = Field(min_length=1, max_length=200)
    caminho: str = Field(
        min_length=1,
        max_length=500,
        description="Caminho relativo (sem absoluto, '..' ou unidade de disco).",
    )
    sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    descricao: str | None = Field(default=None, max_length=4000)


class ImpactoEvidencia(_ModeloInvestigacao):
    evidencia_id: int
    titulo: str
    competencia: str | None = None
    source_line: int | None = None
    status_revalidacao: StatusRevalidacao
    arquivo_sha256: str | None = None
    revalidado_sha256: str | None = None
    sha_atual: str | None = None


class ImpactoInvestigacao(_ModeloInvestigacao):
    investigacao_id: int
    titulo: str
    status: StatusInvestigacao
    evidencias: list[ImpactoEvidencia]


class ImpactosResponse(_ModeloInvestigacao):
    total_investigacoes: int
    total_evidencias: int
    itens: list[ImpactoInvestigacao]
    avisos: list[str] = Field(default_factory=list)


class ShaCompetenciaResponse(_ModeloInvestigacao):
    """SHA do build publicado usado na revalidação de evidências."""

    competencia: str
    sha_atual: str | None = None
    build_run_id: str | None = None
    disponivel: bool
    aviso: str | None = None


__all__ = [
    "ComentarioCreate",
    "ComentarioItem",
    "DocumentoCreate",
    "DocumentoItem",
    "EvidenciaCreate",
    "EvidenciaItem",
    "HistoricoItem",
    "ImpactoEvidencia",
    "ImpactoInvestigacao",
    "ImpactosResponse",
    "InvestigacaoCreate",
    "InvestigacaoDetalhe",
    "InvestigacaoResumo",
    "InvestigacaoUpdate",
    "InvestigacoesListaResponse",
    "PrioridadeInvestigacao",
    "ResumoInvestigacoes",
    "ShaCompetenciaResponse",
    "StatusInvestigacao",
    "StatusRevalidacao",
]
