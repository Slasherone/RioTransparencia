"""Rotas analíticas somente leitura sobre a folha publicada.

O router não monta SQL nem calcula valores: recebe parâmetros validados pelo
FastAPI, delega ao :class:`AnalyticsService` e devolve o contrato Pydantic com o
envelope de proveniência (D019). As rotas agregadas nunca expõem ``nome`` ou
``matricula``; ``/analytics/ranking`` é a porta detalhada (D023).
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from riotransparencia.api.deps import get_analytics_service
from riotransparencia.api.schemas import (
    ComposicaoResponse,
    ConcentracaoResponse,
    DistribuicaoResponse,
    EvolucaoTipoResponse,
    RankingResponse,
    ResumoResponse,
    SerieResponse,
)
from riotransparencia.api.services.analytics import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"])

ServiceDep = Annotated[AnalyticsService, Depends(get_analytics_service)]

CompetenciaQuery = Annotated[
    str, Query(pattern=r"^\d{6}$", description="Competência no formato AAAAMM.")
]
ConjuntoQuery = Annotated[
    str | None,
    Query(
        pattern=r"^[a-z0-9_]+(@[0-9]+)?$",
        description="Conjunto de folha versionado (padrão: folha_mensal).",
    ),
]


@router.get("/resumo", response_model=ResumoResponse)
def resumo(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
) -> ResumoResponse:
    """Agregados de uma competência no conjunto de folha declarado."""
    return service.resumo(competencia, conjunto)


@router.get("/serie", response_model=SerieResponse)
def serie(
    service: ServiceDep,
    de: Annotated[str, Query(pattern=r"^\d{6}$", description="Competência inicial.")],
    ate: Annotated[str, Query(pattern=r"^\d{6}$", description="Competência final.")],
    conjunto: ConjuntoQuery = None,
    metrica: Annotated[
        Literal[
            "registros",
            "soma_bruto",
            "soma_liquido",
            "media_bruta",
            "mediana_bruta",
        ],
        Query(description="Métrica da série."),
    ] = "registros",
) -> SerieResponse:
    """Série por competência; valores monetários voltam como string decimal."""
    return service.serie(conjunto, metrica, de, ate)


@router.get("/distribuicao", response_model=DistribuicaoResponse)
def distribuicao(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    faixas: Annotated[
        str | None,
        Query(
            description=(
                "Faixas 'min-max' ou 'min+' separadas por vírgula. "
                "Padrão: 0-5000,5000-10000,10000-20000,20000-50000,50000+."
            )
        ),
    ] = None,
) -> DistribuicaoResponse:
    """Distribuição por faixas de valor bruto e percentis da competência."""
    return service.distribuicao(competencia, conjunto, faixas)


@router.get("/ranking", response_model=RankingResponse)
def ranking(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    limite: Annotated[int, Query(ge=1, le=500, description="Registros retornados.")] = 25,
    ordem: Annotated[
        Literal["bruto", "bruto_menor"], Query(description="Sentido da ordenação.")
    ] = "bruto",
) -> RankingResponse:
    """**Porta detalhada (D023):** maiores (ou menores) registros de valor bruto.

    Esta rota devolve ``nome``, ``matricula`` e valores individuais. Ela existe
    **apenas para uso local e explícito do operador**; não deve ser consumida
    pelo Rio Copilot, por subagentes remotos nem por exportações agregadas.
    Cada item é um registro de pagamento — não uma pessoa — e a mesma matrícula
    pode aparecer em mais de uma posição (D027).
    """
    return service.ranking(competencia, conjunto, limite, ordem)


@router.get("/concentracao", response_model=ConcentracaoResponse)
def concentracao(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
) -> ConcentracaoResponse:
    """Participação do 1%/5%/10% mais bem remunerado, Gini e Lorenz.

    A unidade é **registro de pagamento**, não pessoa. ``top1_pct``/``top5_pct``/
    ``top10_pct`` são participação populacional (registros com valor bruto acima
    de p99/p95/p90); ``maior_registro_pct`` e ``top5_registros_pct``/
    ``top10_registros_pct`` são as métricas de maiores registros individuais.
    """
    return service.concentracao(competencia, conjunto)


@router.get("/composicao", response_model=ComposicaoResponse)
def composicao(
    competencia: CompetenciaQuery,
    service: ServiceDep,
) -> ComposicaoResponse:
    """Todos os tipos de folha da competência, com o conjunto de cada um."""
    return service.composicao(competencia)


@router.get("/evolucao-tipo", response_model=EvolucaoTipoResponse)
def evolucao_tipo(
    service: ServiceDep,
    de: Annotated[str, Query(pattern=r"^\d{6}$", description="Competência inicial.")],
    ate: Annotated[str, Query(pattern=r"^\d{6}$", description="Competência final.")],
    tipos: Annotated[str, Query(description="Até 5 tipos de folha separados por vírgula.")],
    metrica: Annotated[
        Literal["registros", "soma_bruto"], Query(description="Métrica das séries.")
    ] = "registros",
) -> EvolucaoTipoResponse:
    """Séries paralelas de até cinco tipos no período; não soma naturezas distintas."""
    return service.evolucao_tipo(de, ate, tipos, metrica)
