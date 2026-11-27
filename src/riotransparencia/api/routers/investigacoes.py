"""Rotas do módulo de investigações (Fase 7).

Somente dados operacionais locais: o módulo não envia conteúdo para serviços
externos. Evidências são referências a arquivos/linhas oficiais, não cópias.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status

from riotransparencia.api.deps import get_investigacoes_service
from riotransparencia.api.schemas_investigacoes import (
    ComentarioCreate,
    ComentarioItem,
    DocumentoCreate,
    DocumentoItem,
    EvidenciaCreate,
    EvidenciaItem,
    ImpactosResponse,
    InvestigacaoCreate,
    InvestigacaoDetalhe,
    InvestigacaoUpdate,
    InvestigacoesListaResponse,
    ShaCompetenciaResponse,
)
from riotransparencia.api.services.investigacoes import InvestigacoesService

router = APIRouter(prefix="/investigacoes", tags=["investigacoes"])

ServiceDep = Annotated[InvestigacoesService, Depends(get_investigacoes_service)]
AutorQuery = Annotated[str | None, Query(max_length=120, description="Autor da ação (opcional).")]


@router.get("", response_model=InvestigacoesListaResponse)
def listar(
    service: ServiceDep,
    status_filtro: Annotated[
        Literal[
            "nova",
            "em_analise",
            "aguardando_documentacao",
            "aguardando_validacao",
            "concluida",
            "arquivada",
        ]
        | None,
        Query(alias="status", description="Filtro por status."),
    ] = None,
    prioridade: Annotated[
        Literal["baixa", "media", "alta", "critica"] | None,
        Query(description="Filtro por prioridade."),
    ] = None,
    categoria: Annotated[str | None, Query(max_length=80)] = None,
    busca: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InvestigacoesListaResponse:
    """Lista investigações com filtros e resumo por status."""
    return service.listar(
        status=status_filtro,
        prioridade=prioridade,
        categoria=categoria,
        busca=busca,
        limit=limit,
        offset=offset,
    )


@router.post("", response_model=InvestigacaoDetalhe, status_code=status.HTTP_201_CREATED)
def criar(dados: InvestigacaoCreate, service: ServiceDep) -> InvestigacaoDetalhe:
    """Cria uma investigação; nenhum dado da folha é copiado."""
    return service.criar(dados)


@router.get("/impactos", response_model=ImpactosResponse)
def impactos(service: ServiceDep) -> ImpactosResponse:
    """Investigações com evidências cujo arquivo publicado mudou ou sumiu."""
    return service.impactos()


@router.get("/sha-atual", response_model=ShaCompetenciaResponse)
def sha_atual(
    competencia: Annotated[str, Query(pattern=r"^\d{6}$")],
    service: ServiceDep,
) -> ShaCompetenciaResponse:
    """SHA do build publicado; fonte única do botão “Usar SHA atual”."""
    return service.sha_atual_competencia(competencia)


@router.get("/{investigacao_id}", response_model=InvestigacaoDetalhe)
def obter(investigacao_id: int, service: ServiceDep) -> InvestigacaoDetalhe:
    """Detalhe com evidências, comentários, documentos, histórico e impacto."""
    return service.obter(investigacao_id)


@router.patch("/{investigacao_id}", response_model=InvestigacaoDetalhe)
def atualizar(
    investigacao_id: int,
    dados: InvestigacaoUpdate,
    service: ServiceDep,
    autor: AutorQuery = None,
) -> InvestigacaoDetalhe:
    """Atualiza campos e registra cada mudança no histórico."""
    return service.atualizar(investigacao_id, dados, autor)


@router.post(
    "/{investigacao_id}/comentarios",
    response_model=ComentarioItem,
    status_code=status.HTTP_201_CREATED,
)
def comentar(
    investigacao_id: int, dados: ComentarioCreate, service: ServiceDep
) -> ComentarioItem:
    """Adiciona comentário ao histórico de trabalho."""
    return service.comentar(investigacao_id, dados)


@router.post(
    "/{investigacao_id}/evidencias",
    response_model=EvidenciaItem,
    status_code=status.HTTP_201_CREATED,
)
def adicionar_evidencia(
    investigacao_id: int,
    dados: EvidenciaCreate,
    service: ServiceDep,
    autor: AutorQuery = None,
) -> EvidenciaItem:
    """Registra referência de evidência (competência, SHA, linha, critério)."""
    return service.adicionar_evidencia(investigacao_id, dados, autor)


@router.post(
    "/{investigacao_id}/evidencias/{evidencia_id}/revalidar",
    response_model=EvidenciaItem,
)
def revalidar_evidencia(
    investigacao_id: int,
    evidencia_id: int,
    service: ServiceDep,
    autor: AutorQuery = None,
) -> EvidenciaItem:
    """Marca a evidência como conferida contra o build publicado atual."""
    return service.revalidar_evidencia(investigacao_id, evidencia_id, autor)


@router.post(
    "/{investigacao_id}/documentos",
    response_model=DocumentoItem,
    status_code=status.HTTP_201_CREATED,
)
def adicionar_documento(
    investigacao_id: int, dados: DocumentoCreate, service: ServiceDep
) -> DocumentoItem:
    """Registra metadados de um documento local (sem copiar o arquivo)."""
    return service.adicionar_documento(investigacao_id, dados)


@router.get("/{investigacao_id}/dossie")
def dossie(
    investigacao_id: int,
    service: ServiceDep,
    formato: Annotated[Literal["html", "csv", "pdf", "xlsx"], Query()] = "html",
) -> Response:
    """Dossiê de trabalho em HTML/CSV; PDF requer reportlab autorizado."""
    conteudo, media_type, nome = service.dossie(investigacao_id, formato)
    return Response(
        content=conteudo,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )
