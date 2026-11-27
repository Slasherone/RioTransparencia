"""Rotas de monitoramento, alertas e Central de Inteligência (Fase 7)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status

from riotransparencia.api.deps import get_monitoramento_service
from riotransparencia.api.schemas_monitoramento import (
    AlertaItem,
    AlertasResponse,
    AlertaUpdate,
    AvaliacaoResponse,
    CentralResponse,
    FavoritoCreate,
    FavoritoItem,
    FavoritosResponse,
    FonteResponse,
    IndividualResponse,
    InstitucionalResponse,
    RegraHistoricoResponse,
    RegraItem,
    RegrasResponse,
    RegraUpdate,
)
from riotransparencia.api.services.monitoramento import MonitoramentoService

router = APIRouter(prefix="/monitoramento", tags=["monitoramento"])

ServiceDep = Annotated[MonitoramentoService, Depends(get_monitoramento_service)]
CompetenciaQuery = Annotated[str | None, Query(pattern=r"^\d{6}$")]


@router.get("/fonte", response_model=FonteResponse)
def fonte(service: ServiceDep) -> FonteResponse:
    """Saúde da fonte: competências, lacunas, falhas, ETL e qualidade."""
    return service.fonte()


@router.get("/institucional", response_model=InstitucionalResponse)
def institucional(
    service: ServiceDep, competencia: CompetenciaQuery = None
) -> InstitucionalResponse:
    """Variação institucional por órgão contra a competência anterior."""
    return service.institucional(competencia)


@router.get("/favoritos", response_model=FavoritosResponse)
def listar_favoritos(service: ServiceDep) -> FavoritosResponse:
    """Lista favoritos locais de matrícula/órgão."""
    return service.listar_favoritos()


@router.post("/favoritos", response_model=FavoritoItem, status_code=status.HTTP_201_CREATED)
def adicionar_favorito(dados: FavoritoCreate, service: ServiceDep) -> FavoritoItem:
    """Adiciona/atualiza um favorito (matrícula ou órgão)."""
    return service.adicionar_favorito(dados)


@router.delete("/favoritos/{favorito_id}", status_code=status.HTTP_204_NO_CONTENT)
def remover_favorito(favorito_id: int, service: ServiceDep) -> Response:
    """Remove um favorito pelo ID."""
    service.remover_favorito(favorito_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/individual", response_model=IndividualResponse)
def individual(service: ServiceDep) -> IndividualResponse:
    """Resumo dos favoritos individuais (matrícula/órgão)."""
    return service.individual()


@router.get("/regras", response_model=RegrasResponse)
def listar_regras(service: ServiceDep) -> RegrasResponse:
    """Regras de alerta versionadas e seus parâmetros atuais."""
    return service.listar_regras()


@router.get("/regras/{chave}/historico", response_model=RegraHistoricoResponse)
def historico_regra(chave: str, service: ServiceDep) -> RegraHistoricoResponse:
    """Histórico de versões/parâmetros de uma regra."""
    return service.historico_regra(chave)


@router.put("/regras/{chave}", response_model=RegraItem)
def atualizar_regra(chave: str, dados: RegraUpdate, service: ServiceDep) -> RegraItem:
    """Atualiza ativo/parâmetros de uma regra e incrementa a versão."""
    return service.atualizar_regra(chave, dados)


@router.post("/alertas/avaliar", response_model=AvaliacaoResponse)
def avaliar(service: ServiceDep, competencia: CompetenciaQuery = None) -> AvaliacaoResponse:
    """Avalia as regras ativas e grava/atualiza alertas da competência."""
    return service.avaliar(competencia)


@router.get("/alertas", response_model=AlertasResponse)
def listar_alertas(
    service: ServiceDep,
    status_alerta: Annotated[
        Literal["novo", "lido", "arquivado"] | None,
        Query(alias="status"),
    ] = None,
    competencia: CompetenciaQuery = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AlertasResponse:
    """Lista alertas com filtros e paginação."""
    return service.listar_alertas(
        status=status_alerta,
        competencia=competencia,
        limit=limit,
        offset=offset,
    )


@router.patch("/alertas/{alerta_id}", response_model=AlertaItem)
def atualizar_alerta(
    alerta_id: int, dados: AlertaUpdate, service: ServiceDep
) -> AlertaItem:
    """Atualiza o status do alerta (novo/lido/arquivado)."""
    return service.atualizar_alerta(alerta_id, dados)


@router.get("/central", response_model=CentralResponse)
def central(service: ServiceDep, competencia: CompetenciaQuery = None) -> CentralResponse:
    """Achados da Central de Inteligência para a competência."""
    return service.central(competencia)
