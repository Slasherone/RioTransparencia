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
    AnomaliasRegistrosResponse,
    AnomaliasResponse,
    ComparacaoResponse,
    ComposicaoResponse,
    ConcentracaoRegistrosResponse,
    ConcentracaoResponse,
    DistribuicaoResponse,
    EvolucaoOrgaoResponse,
    EvolucaoTipoResponse,
    OrgaosResponse,
    PerfilResponse,
    RankingResponse,
    ResumoResponse,
    SerieResponse,
    SupersalariosRegistrosRequest,
    SupersalariosRegistrosResponse,
    SupersalariosResponse,
    TetoResponse,
    TimelineResponse,
)
from riotransparencia.api.services.analytics import (
    K_MINIMO_PADRAO,
    LIMIAR_VARIACAO_MAXIMO,
    LIMIAR_VARIACAO_PADRAO,
    AnalyticsService,
)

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
AreaQuery = Annotated[
    str | None,
    Query(
        description=(
            "Recorte por área do mapeamento_ua@1: Saúde, Educação, Administração, "
            "Outros ou Não classificado. Aplicado no SQL, nunca em Python."
        )
    ),
]
PrecosQuery = Annotated[
    Literal["nominal", "real"],
    Query(description="Valores nominais (padrão) ou corrigidos pelo IPCA."),
]
ReferenciaQuery = Annotated[
    str | None,
    Query(
        pattern=r"^\d{6}$",
        description="Competência de referência do IPCA (padrão: fim do intervalo).",
    ),
]
OrdemRankingQuery = Annotated[
    Literal[
        "bruto",
        "bruto_menor",
        "liquido",
        "liquido_menor",
        "nome",
        "nome_desc",
        "unidade",
        "unidade_desc",
        "tipo_folha",
        "tipo_folha_desc",
    ],
    Query(description="Ordem dos registros detalhados."),
]
OrdemAnomaliasQuery = Annotated[
    Literal[
        "desvio",
        "desvio_menor",
        "bruto",
        "bruto_menor",
        "liquido",
        "liquido_menor",
        "nome",
        "nome_desc",
        "unidade",
        "unidade_desc",
        "tipo_folha",
        "tipo_folha_desc",
    ],
    Query(description="Ordem dos registros marcados."),
]
RecorteConcentracaoQuery = Annotated[
    Literal["top1", "top5", "top10"],
    Query(description="Recorte populacional: 1%, 5% ou 10% mais bem remunerados."),
]


@router.get("/resumo", response_model=ResumoResponse)
def resumo(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    area: AreaQuery = None,
) -> ResumoResponse:
    """Agregados de uma competência no conjunto de folha declarado."""
    return service.resumo(competencia, conjunto, area)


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
    area: AreaQuery = None,
    precos: PrecosQuery = "nominal",
    referencia: ReferenciaQuery = None,
) -> SerieResponse:
    """Série por competência; valores monetários voltam como string decimal.

    Com ``precos=real``, o bloco ``correcao`` informa a série oficial do IPCA e
    a referência. Se a série não estiver disponível, a resposta volta nominal
    com aviso explícito — o funcionamento nominal nunca depende da rede.
    """
    return service.serie(conjunto, metrica, de, ate, area, precos, referencia)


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
    limite: Annotated[
        int, Query(ge=1, le=500, description="Tamanho da página (1 a 500).")
    ] = 25,
    offset: Annotated[
        int, Query(ge=0, description="Deslocamento na ordem completa (paginação).")
    ] = 0,
    ordem: OrdemRankingQuery = "bruto",
    area: AreaQuery = None,
) -> RankingResponse:
    """**Porta detalhada (D023):** páginas do ranking completo de registros.

    Esta rota devolve ``nome``, ``matricula`` e valores individuais. Ela existe
    **apenas para uso local e explícito do operador**; não deve ser consumida
    pelo Rio Copilot, por subagentes remotos nem por exportações agregadas.
    Cada item é um registro de pagamento — não uma pessoa — e a mesma matrícula
    pode aparecer em mais de uma posição (D027). ``total`` permite paginar por
    todos os registros sem carregar a base inteira no navegador.
    """
    return service.ranking(competencia, conjunto, limite, ordem, area, offset)


@router.get("/concentracao", response_model=ConcentracaoResponse)
def concentracao(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    area: AreaQuery = None,
) -> ConcentracaoResponse:
    """Participação do 1%/5%/10% mais bem remunerado, Gini e Lorenz.

    A unidade é **registro de pagamento**, não pessoa. ``top1_pct``/``top5_pct``/
    ``top10_pct`` são participação populacional (registros com valor bruto acima
    de p99/p95/p90); ``maior_registro_pct`` e ``top5_registros_pct``/
    ``top10_registros_pct`` são as métricas de maiores registros individuais.
    ``area`` aplica o recorte do ``mapeamento_ua@1`` em todos os cálculos.
    """
    return service.concentracao(competencia, conjunto, area)


@router.get("/concentracao/registros", response_model=ConcentracaoRegistrosResponse)
def concentracao_registros(
    competencia: CompetenciaQuery,
    recorte: RecorteConcentracaoQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    area: AreaQuery = None,
    limite: Annotated[
        int, Query(ge=1, le=500, description="Tamanho da página (1 a 500).")
    ] = 50,
    offset: Annotated[int, Query(ge=0, description="Deslocamento na página.")] = 0,
    ordem: OrdemRankingQuery = "bruto",
) -> ConcentracaoRegistrosResponse:
    """**Porta detalhada (D023):** quem compõe o top 1%, 5% ou 10% populacional.

    Reaplica o mesmo limiar (p99/p95/p90) do agregado e inclui empates inteiros.
    Expõe nome, matrícula e valores individuais; uso local e explícito.
    """
    return service.concentracao_registros(
        competencia, conjunto, recorte, limite, offset, ordem, area
    )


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
    tipos: Annotated[
        str, Query(max_length=500, description="Até 5 tipos de folha separados por vírgula.")
    ],
    metrica: Annotated[
        Literal["registros", "soma_bruto"], Query(description="Métrica das séries.")
    ] = "registros",
    precos: PrecosQuery = "nominal",
    referencia: ReferenciaQuery = None,
) -> EvolucaoTipoResponse:
    """Séries paralelas de até cinco tipos no período; não soma naturezas distintas."""
    return service.evolucao_tipo(de, ate, tipos, metrica, precos, referencia)


@router.get("/orgaos", response_model=OrgaosResponse)
def orgaos(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
) -> OrgaosResponse:
    """Recorte por órgão/área do ``mapeamento_ua@1`` na competência.

    Agrega por órgão (nunca por pessoa) e expõe a cobertura do mapeamento:
    ``mapeado_alta``, ``mapeado_media``, ``inferido`` e ``nao_mapeado``. Prefixos
    sem evidência aparecem juntos como ``NAO-MAPEADO``; nada é escondido.
    """
    return service.orgaos(competencia, conjunto)


@router.get("/evolucao-orgao", response_model=EvolucaoOrgaoResponse)
def evolucao_orgao(
    service: ServiceDep,
    de: Annotated[str, Query(pattern=r"^\d{6}$", description="Competência inicial.")],
    ate: Annotated[str, Query(pattern=r"^\d{6}$", description="Competência final.")],
    orgaos: Annotated[
        str,
        Query(
            max_length=500,
            description="Até 5 identificadores de órgão separados por vírgula.",
        ),
    ],
    conjunto: ConjuntoQuery = None,
    metrica: Annotated[
        Literal["registros", "soma_bruto"], Query(description="Métrica das séries.")
    ] = "registros",
    precos: PrecosQuery = "nominal",
    referencia: ReferenciaQuery = None,
) -> EvolucaoOrgaoResponse:
    """Séries paralelas de até cinco órgãos; órgão sem dados volta vazio com aviso."""
    return service.evolucao_orgao(de, ate, conjunto, metrica, orgaos, precos, referencia)


@router.get("/supersalarios", response_model=SupersalariosResponse)
def supersalarios(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    faixas: Annotated[
        str | None,
        Query(
            max_length=200,
            description=(
                "Limites absolutos de valor bruto separados por vírgula (piso "
                "inclusivo). Padrão: 20000,30000,40000,50000."
            ),
        ),
    ] = None,
    area: AreaQuery = None,
) -> SupersalariosResponse:
    """Registros acima de faixas absolutas, por tipo, e recorrência agregada.

    Faixas são filtros analíticos, não limites jurídicos. A recorrência percorre
    toda a série do conjunto e devolve apenas a distribuição agregada — nunca
    matrícula ou nome.
    """
    return service.supersalarios(competencia, conjunto, faixas, area)


@router.post("/supersalarios/registros", response_model=SupersalariosRegistrosResponse)
def supersalarios_registros(
    payload: SupersalariosRegistrosRequest,
    service: ServiceDep,
) -> SupersalariosRegistrosResponse:
    """**Porta detalhada (D023):** registros individuais acima de um piso.

    Corpo JSON (não query string) para que uma eventual busca por nome ou
    matrícula não seja gravada em URL/histórico. Uso local e explícito; a rota
    recebe ``Cache-Control: no-store`` e não alimenta Copilot nem exportações.
    """
    return service.supersalarios_registros(
        payload.competencia,
        payload.conjunto,
        payload.piso,
        payload.area,
        payload.tipo_folha,
        payload.busca,
        payload.ordem,
        payload.offset,
        payload.limite,
    )


@router.get("/anomalias", response_model=AnomaliasResponse)
def anomalias(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    metodo: Annotated[
        Literal["iqr", "zscore"], Query(description="Método estatístico.")
    ] = "iqr",
    limiar: Annotated[
        float | None,
        Query(
            gt=0,
            le=10,
            description=(
                "Limiar do método. Padrões: 1.5 para IQR e 3 para z-score."
            ),
        ),
    ] = None,
) -> AnomaliasResponse:
    """Outliers de valor bruto por IQR ou z-score.

    ``outliers`` soma as duas caudas; as contagens inferior e superior aparecem
    separadas. Outlier **não** é irregularidade. A rota é agregada e não expõe
    nome nem matrícula.
    """
    return service.anomalias(competencia, conjunto, metodo, limiar)


@router.get("/anomalias/registros", response_model=AnomaliasRegistrosResponse)
def anomalias_registros(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    metodo: Annotated[
        Literal["iqr", "zscore"], Query(description="Método estatístico.")
    ] = "iqr",
    limiar: Annotated[
        float | None,
        Query(gt=0, le=10, description="Limiar do método (padrões: 1.5 IQR / 3 z-score)."),
    ] = None,
    limite: Annotated[
        int, Query(ge=1, le=500, description="Tamanho da página (1 a 500).")
    ] = 50,
    offset: Annotated[int, Query(ge=0, description="Deslocamento na página.")] = 0,
    ordem: OrdemAnomaliasQuery = "desvio",
) -> AnomaliasRegistrosResponse:
    """**Porta detalhada (D023):** registros marcados como outliers, paginados.

    Devolve ``nome``, ``matrícula`` e valores individuais. Uso apenas local e
    explícito do operador; não deve ser consumida pelo Rio Copilot, por
    subagentes remotos nem por exportações agregadas. A ordem padrão é por
    distância além do limite (``desvio``), seguida de valor bruto.
    """
    return service.anomalias_registros(
        competencia, conjunto, metodo, limiar, limite, offset, ordem
    )


@router.get("/teto", response_model=TetoResponse)
def teto(
    competencia: CompetenciaQuery,
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
) -> TetoResponse:
    """Classificação indicativa em relação ao subsídio do Prefeito.

    Usa tabela de vigência (nunca valor único) e ``valor_bruto`` como base. A
    fonte não informa quais parcelas entram no teto: a classificação é
    indicativa e nunca conclusão jurídica.
    """
    return service.teto(competencia, conjunto)


@router.get("/comparacao", response_model=ComparacaoResponse)
def comparacao(
    matricula: Annotated[
        str,
        Query(
            min_length=1,
            max_length=32,
            pattern=r"^[0-9A-Za-z._-]+$",
            description="Matrícula como texto exato; zeros à esquerda são preservados.",
        ),
    ],
    service: ServiceDep,
    competencia: Annotated[
        str | None,
        Query(
            pattern=r"^\d{6}$",
            description="Competência comparada; padrão: a mais recente da matrícula.",
        ),
    ] = None,
    conjunto: ConjuntoQuery = None,
    grupo: Annotated[
        Literal["orgao", "area", "geral"],
        Query(description="Grupo de referência: mesmo órgão, mesma área ou Prefeitura."),
    ] = "orgao",
    metrica: Annotated[
        Literal["bruto", "liquido"], Query(description="Valor comparado.")
    ] = "bruto",
    k_minimo: Annotated[
        int,
        Query(
            ge=1,
            le=100,
            description="Mínimo de registros e de matrículas para exibir estatísticas.",
        ),
    ] = K_MINIMO_PADRAO,
) -> ComparacaoResponse:
    """**Porta detalhada (D023):** compara um registro com um grupo de referência.

    Devolve apenas agregados do grupo; nenhum nome ou matrícula de terceiros.
    Grupos menores que ``k_minimo`` têm as estatísticas suprimidas.
    """
    return service.comparacao(matricula, competencia, conjunto, grupo, metrica, k_minimo)


@router.get("/timeline", response_model=TimelineResponse)
def timeline(
    matricula: Annotated[
        str,
        Query(
            min_length=1,
            max_length=32,
            pattern=r"^[0-9A-Za-z._-]+$",
            description="Matrícula como texto exato; zeros à esquerda são preservados.",
        ),
    ],
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    limite_competencias: Annotated[
        int, Query(ge=1, le=70, description="Competências mais recentes da matrícula.")
    ] = 70,
    limiar_variacao: Annotated[
        float,
        Query(
            ge=0,
            le=float(LIMIAR_VARIACAO_MAXIMO),
            description="Variação percentual mínima para evento.",
        ),
    ] = float(LIMIAR_VARIACAO_PADRAO),
) -> TimelineResponse:
    """**Porta detalhada (D023):** eventos observacionais de uma matrícula.

    Não infere admissão, desligamento ou situação funcional. Ausência de
    registro vira lacuna, nunca conclusão.
    """
    return service.timeline(matricula, conjunto, limite_competencias, limiar_variacao)


@router.get("/perfil", response_model=PerfilResponse)
def perfil(
    matricula: Annotated[
        str,
        Query(
            min_length=1,
            max_length=32,
            pattern=r"^[0-9A-Za-z._-]+$",
            description="Matrícula como texto exato; zeros à esquerda são preservados.",
        ),
    ],
    service: ServiceDep,
    conjunto: ConjuntoQuery = None,
    limite_competencias: Annotated[
        int, Query(ge=1, le=70, description="Competências mais recentes da matrícula.")
    ] = 70,
) -> PerfilResponse:
    """**Porta detalhada (D023):** histórico individual de uma matrícula.

    Devolve vínculos observados (separados, nunca consolidados), série de
    registros, resumo e posição por registro. Uso apenas local; não deve ser
    consumida pelo Rio Copilot nem por exportações agregadas.
    """
    return service.perfil(matricula, conjunto, limite_competencias)
