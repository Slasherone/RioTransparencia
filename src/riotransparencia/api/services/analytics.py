"""Serviço analítico somente leitura sobre as views DuckDB publicadas.

Camadas (ARCHITECTURE §4.2): o router não monta SQL; este serviço recebe
parâmetros já validados pela rota, resolve o conjunto de folha versionado e
executa **consultas fixas e parametrizadas**. Nenhum texto do usuário entra na
estrutura da consulta: nomes de view/coluna/métrica vêm de dicionários
fechados no código e os valores viajam como parâmetros ``?``.

Privacidade (D023/D047):

- as rotas agregadas (resumo, série, distribuição, concentração, composição)
  nunca projetam ``nome`` nem ``matricula``;
- apenas o ranking é a **porta detalhada** e devolve linhas individuais, uso
  estritamente local; o resultado não deve ir para o Copilot nem para
  exportações agregadas.

Multiplicidade de chave de negócio **nunca** é consolidada (D027): as somas
usam todos os registros publicados e a contagem de linhas em chave múltipla é
exposta em separado. Duplicidade exata também é preservada nesta entrega
(política ``preservar``), declarada no envelope.

Cache: TTL de 30 s por ``(rota, parâmetros normalizados)``. A sessão DuckDB é a
compartilhada de ``etl.views.open_session`` (uma conexão + lock, D017/D051);
ela permanece aberta durante a vida do processo e nunca é fechada a cada
requisição — fechar derrubaria a sessão cacheada usada pelas demais rotas.
"""

from __future__ import annotations

import functools
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar

import duckdb

from riotransparencia.analytics import mapeamento as mapeamento_mod
from riotransparencia.analytics.mapeamento import (
    AREAS,
    MAPEAMENTO_VERSION,
    PREFIXOS,
    Orgao,
    mapear,
)
from riotransparencia.analytics.teto import teto_para
from riotransparencia.api.errors import (
    ParametroInvalido,
    RecursoNaoEncontrado,
    ServicoIndisponivel,
)
from riotransparencia.api.schemas import (
    AnomaliaFaixaValor,
    AnomaliaPorTipo,
    AnomaliaReferencia,
    AnomaliaRegistroItem,
    AnomaliasRegistrosResponse,
    AnomaliasResponse,
    CoberturaMapeamento,
    ComposicaoResponse,
    ComposicaoTipo,
    ConcentracaoResponse,
    DistribuicaoResponse,
    Envelope,
    EnvelopeConjunto,
    EvolucaoOrgaoResponse,
    EvolucaoOrgaoSerie,
    EvolucaoTipoResponse,
    EvolucaoTipoSerie,
    FaixaDistribuicao,
    LorenzPonto,
    MapeamentoInfo,
    OrgaoItem,
    OrgaosResponse,
    PercentisDistribuicao,
    PerfilPosicao,
    PerfilResponse,
    PerfilResumo,
    PerfilSerieItem,
    PerfilVinculo,
    RankingItem,
    RankingResponse,
    Recorrencia,
    RecorrenciaFaixa,
    ResumoResponse,
    SeriePonto,
    SerieResponse,
    SupersalarioFaixa,
    SupersalariosResponse,
    SupersalarioTipo,
    TetoClassificacao,
    TetoInfo,
    TetoPorTipo,
    TetoResponse,
)
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import AnalyticsSession, open_session, reset_sessions

T = TypeVar("T")

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 30.0
CONJUNTO_PADRAO = "folha_mensal"
FAIXAS_PADRAO = "0-5000,5000-10000,10000-20000,20000-50000,50000+"
MAX_FAIXAS = 20

#: Faixas absolutas padrão de supersalários (piso inclusivo, em reais).
FAIXAS_SUPERSALARIO_PADRAO: tuple[Decimal, ...] = (
    Decimal(20000),
    Decimal(30000),
    Decimal(40000),
    Decimal(50000),
)
MAX_LIMITES_SUPERSALARIO = 10
#: Faixas analíticas fixas do histograma de anomalias; não são o critério.
FAIXAS_ANOMALIA_VALOR: tuple[tuple[str, Decimal, Decimal | None], ...] = (
    ("0-10000", Decimal(0), Decimal(10000)),
    ("10000-20000", Decimal(10000), Decimal(20000)),
    ("20000-30000", Decimal(20000), Decimal(30000)),
    ("30000-40000", Decimal(30000), Decimal(40000)),
    ("40000-50000", Decimal(40000), Decimal(50000)),
    ("50000+", Decimal(50000), None),
)
#: Limiar padrão de cada método (o usuário pode sobrescrever).
LIMIAR_PADRAO: dict[str, Decimal] = {"iqr": Decimal("1.5"), "zscore": Decimal(3)}
MAX_LIMIAR = Decimal(10)

#: Métricas permitidas na série. A expressão SQL é fixa por chave: o nome da
#: métrica nunca é interpolado no SQL.
METRICAS_SERIE: dict[str, tuple[str, bool]] = {
    "registros": ("count(*)", False),
    "soma_bruto": ("sum(valor_bruto)", True),
    "soma_liquido": ("sum(valor_liquido)", True),
    "media_bruta": ("avg(valor_bruto)", True),
    "mediana_bruta": ("quantile_cont(valor_bruto, 0.5)", True),
}

METRICAS_EVOLUCAO: dict[str, tuple[str, bool]] = {
    "registros": ("count(*)", False),
    "soma_bruto": ("sum(valor_bruto)", True),
}

_ORDEM_RANKING = {
    "bruto": "valor_bruto DESC",
    "bruto_menor": "valor_bruto ASC",
}

_RE_COMPETENCIA = re.compile(r"^\d{6}$")
_RE_FAIXA_FECHADA = re.compile(r"^(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)$")
_RE_FAIXA_ABERTA = re.compile(r"^(\d+(?:\.\d+)?)\+$")
_RE_CONJUNTO = re.compile(r"^([a-z0-9_]+)(?:@([0-9]+))?$")
_RE_LIMITE = re.compile(r"^\d+(?:\.\d+)?$")
_RE_MATRICULA = re.compile(r"^[0-9A-Za-z._-]{1,32}$")
_RE_ORGAO_ID = re.compile(r"^[0-9A-Za-z._-]{1,64}$")

# ===========================================================================
# Mapeamento `SIGLA_UA` → órgão/área (D053)
# ===========================================================================
# O mapeamento é por prefixo e versionado. As cláusulas SQL são montadas uma
# única vez a partir de constantes do módulo de mapeamento: nenhum texto do
# usuário entra na estrutura da consulta. `Não classificado` é o complemento
# da união das áreas mapeadas (NOT IN), nunca uma lista de palpites.
_PREFIXO_SQL = "trim(regexp_extract(sigla_ua, '^([^/]+)', 1))"
_CONFIANCA_PESO = {"alta": 0, "media": 1, "baixa": 2}
#: Regra interna de `FUNPREVI (SIGLA)` reutilizada em modo somente leitura.
#: O módulo de mapeamento está fora do escopo desta entrega e não é alterado.
_FUNPREVI_SIGLAS: dict[str, tuple[str, str, str]] = getattr(
    mapeamento_mod, "_FUNPREVI_SIGLAS", {}
)


def _sql_text(value: str) -> str:
    """Literal SQL de texto; só recebe constantes do mapeamento."""
    return "'" + str(value).replace("'", "''") + "'"


def _peso_orgao(orgao: Orgao) -> tuple[int, int]:
    """Ordena metadados: melhor confiança primeiro; inferida por último."""
    return (_CONFIANCA_PESO.get(orgao.confianca, 3), 1 if orgao.inferida else 0)


@functools.lru_cache(maxsize=1)
def _prefixo_orgao() -> dict[str, str]:
    """Mapa prefixo → `orgao_id` a partir de `PREFIXOS` + regra FUNPREVI."""
    mapa = {prefixo: orgao.id for prefixo, orgao in PREFIXOS.items()}
    for sigla, (orgao_id, _nome, _area) in _FUNPREVI_SIGLAS.items():
        mapa[f"FUNPREVI ({sigla})"] = orgao_id
    return mapa


@functools.lru_cache(maxsize=1)
def _orgaos_meta() -> dict[str, Orgao]:
    """Metadados por `orgao_id`, preferindo a evidência de maior confiança."""
    meta: dict[str, Orgao] = {}
    for prefixo in _prefixo_orgao():
        orgao = mapear(prefixo).orgao
        atual = meta.get(orgao.id)
        if atual is None or _peso_orgao(orgao) < _peso_orgao(atual):
            meta[orgao.id] = orgao
    meta["NAO-MAPEADO"] = mapear("").orgao
    return meta


def _meta_orgao(orgao_id: str) -> Orgao | None:
    return _orgaos_meta().get(orgao_id)


@functools.lru_cache(maxsize=1)
def _prefixos_por_area() -> dict[str, tuple[str, ...]]:
    """Prefixos que compõem cada área, derivados do mapeamento."""
    acumulado: dict[str, set[str]] = {area: set() for area in AREAS}
    for prefixo, orgao in PREFIXOS.items():
        if orgao.area in acumulado:
            acumulado[orgao.area].add(prefixo)
    for sigla, (_orgao_id, _nome, area) in _FUNPREVI_SIGLAS.items():
        if area in acumulado:
            acumulado[area].add(f"FUNPREVI ({sigla})")
    return {area: tuple(sorted(prefixos)) for area, prefixos in acumulado.items()}


@functools.lru_cache(maxsize=1)
def _areas_com_inferencia() -> frozenset[str]:
    """Áreas cuja lista inclui prefixo de classificação inferida (`E`, `S`)."""
    return frozenset(
        area
        for area, prefixos in _prefixos_por_area().items()
        if any(mapear(prefixo).orgao.inferida for prefixo in prefixos)
    )


@functools.lru_cache(maxsize=1)
def _area_condicoes() -> dict[str, str]:
    """Predicado SQL de cada área, com literais fixos do mapeamento."""
    por_area = _prefixos_por_area()
    mapeadas = sorted(
        {prefixo for area in AREAS if area != "Não classificado" for prefixo in por_area[area]}
    )
    condicoes: dict[str, str] = {}
    for area in AREAS:
        if area == "Não classificado":
            # NOT IN com a união das áreas mapeadas. A subquery de VALUES vira
            # anti-join hash no DuckDB e evita avaliar ~30 igualdades por linha.
            valores = ", ".join(f"({_sql_text(prefixo)})" for prefixo in mapeadas)
            condicoes[area] = (
                f"{_PREFIXO_SQL} NOT IN ("
                f"SELECT * FROM (VALUES {valores}) AS mapeadas(prefixo))"
            )
        else:
            lista = ", ".join(_sql_text(prefixo) for prefixo in por_area[area])
            condicoes[area] = f"{_PREFIXO_SQL} IN ({lista})"
    return condicoes


def _condicao_area(area: str | None) -> str:
    """Fragmento ` AND ...` para o recorte de área (vazio quando ausente)."""
    if area is None:
        return ""
    return f" AND {_area_condicoes()[area]}"


@functools.lru_cache(maxsize=1)
def _orgao_case_sql() -> str:
    """Expressão SQL fixa prefixo → `orgao_id`; não mapeado vira NAO-MAPEADO."""
    ramos = " ".join(
        f"WHEN {_PREFIXO_SQL} = {_sql_text(prefixo)} THEN {_sql_text(orgao_id)}"
        for prefixo, orgao_id in sorted(_prefixo_orgao().items())
    )
    return f"CASE {ramos} ELSE {_sql_text('NAO-MAPEADO')} END"


def _categoria_cobertura(prefixo: str) -> str:
    """Classifica um prefixo nas quatro faixas exclusivas da cobertura."""
    mapeado = mapear(prefixo)
    if not mapeado.mapeado:
        return "nao_mapeado"
    if mapeado.orgao.inferida:
        return "inferido"
    if mapeado.orgao.confianca == "alta":
        return "mapeado_alta"
    return "mapeado_media"


def _mapeamento_info() -> dict[str, str]:
    return {"id": "mapeamento_ua", "versao": MAPEAMENTO_VERSION}


class _TTLCache:
    """Cache em memória com expiração; chave é uma tupla imutável."""

    def __init__(self, ttl_seconds: float) -> None:
        self._ttl = ttl_seconds
        self._entries: dict[tuple[Any, ...], tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get_or_set(self, key: tuple[Any, ...], factory: Callable[[], T]) -> T:
        agora = time.monotonic()
        with self._lock:
            entrada = self._entries.get(key)
            if entrada is not None and entrada[0] > agora:
                return entrada[1]
        # Cálculo fora do lock para não serializar consultas distintas.
        valor = factory()
        with self._lock:
            self._entries[key] = (time.monotonic() + self._ttl, valor)
        return valor


def _money(value: Any) -> str | None:
    """Formata um valor monetário como string decimal, sem passar por float."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        try:
            return format(value.quantize(Decimal("0.01")), "f")
        except ArithmeticError:
            return format(value, "f")
    return f"{float(value):.2f}"


def _pct(parte: Any, total: Any) -> float:
    if not parte or not total:
        return 0.0
    return round(float(parte) / float(total), 6)


def _competencia_str(value: Any) -> str:
    return f"{int(value):06d}"


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _resiliente(func: Callable[..., Any]) -> Callable[..., Any]:
    """Reabre a sessão DuckDB e repete a operação uma única vez após falha.

    A operação inteira (validação + consulta + cache) é idempotente e só lê.
    Erros de domínio (404/422) não são capturados; apenas falhas do DuckDB.
    """

    @functools.wraps(func)
    def wrapper(self, *args: Any, **kwargs: Any) -> Any:
        return self._executar_com_retry(lambda: func(self, *args, **kwargs))

    return wrapper


class AnalyticsService:
    """Fachada de leitura analítica; um serviço por aplicação."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session: AnalyticsSession | None = None
        self._cache = _TTLCache(CACHE_TTL_SECONDS)
        self._session_lock = threading.Lock()

    # ------------------------------------------------------------- infraestrutura
    @property
    def session(self) -> AnalyticsSession:
        """Sessão DuckDB preguiçosa: criar a app não abre o banco analítico.

        Se a sessão cacheada foi fechada externamente (``reset_sessions``,
        script, falha), devolve/se abre uma nova em vez de reutilizar a morta.
        """
        if self._session is None or self._session.closed:
            with self._session_lock:
                if self._session is None or self._session.closed:
                    self._session = open_session(self._settings)
        return self._session

    def _reabrir_sessao(self) -> None:
        """Fecha a sessão cacheada (se houver) e descarta a referência local."""
        reset_sessions()
        with self._session_lock:
            self._session = None

    def _executar_com_retry(self, operacao: Callable[[], T]) -> T:
        """Executa ``operacao``; em falha do DuckDB, reabre e repete uma vez.

        Depois da segunda falha, converte em ``ServicoIndisponivel`` (503) —
        nunca deixa o stack trace cru chegar à resposta HTTP.
        """
        try:
            return operacao()
        except duckdb.Error as exc:
            logger.warning(
                "Sessão analítica DuckDB falhou (%s); reabrindo e repetindo uma vez.",
                type(exc).__name__,
            )
            try:
                self._reabrir_sessao()
                return operacao()
            except duckdb.Error as exc2:
                logger.error(
                    "Sessão analítica continua indisponível após reabertura (%s).",
                    type(exc2).__name__,
                )
                raise ServicoIndisponivel(
                    "O serviço analítico está temporariamente indisponível; "
                    "a consulta não pôde ser concluída após reabrir a sessão DuckDB.",
                    avisos=[
                        "sessao_analitica_indisponivel",
                        "reabertura_apos_falha_duckdb",
                    ],
                ) from exc2

    def _competencias_existentes(self) -> set[str]:
        def carregar() -> set[str]:
            linhas = self.session.query("SELECT DISTINCT competencia FROM v_pagamento ORDER BY 1")
            return {_competencia_str(linha[0]) for linha in linhas}

        return self._cache.get_or_set(("meta", "competencias"), carregar)

    def _competencias_do_conjunto(self, conjunto_id: str, conjunto_versao: int) -> list[str]:
        def carregar() -> list[str]:
            linhas = self.session.query(
                "SELECT DISTINCT competencia FROM v_folha_conjunto "
                "WHERE conjunto_id = ? AND conjunto_versao = ? ORDER BY competencia",
                [conjunto_id, conjunto_versao],
            )
            return [_competencia_str(linha[0]) for linha in linhas]

        return self._cache.get_or_set(
            ("meta", "competencias-conjunto", conjunto_id, conjunto_versao), carregar
        )

    def _conjuntos(self) -> dict[str, dict[str, Any]]:
        def carregar() -> dict[str, dict[str, Any]]:
            diretorio = self._settings.parquet_meta_dir / "conjuntos"
            conjuntos: dict[str, dict[str, Any]] = {}
            if not diretorio.exists():
                return conjuntos
            for caminho in sorted(diretorio.glob("*.json")):
                try:
                    dados = json.loads(caminho.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                identificador = str(dados.get("id", ""))
                versao = int(dados.get("versao", 0))
                atual = conjuntos.get(identificador)
                if atual is None or versao > int(atual.get("versao", 0)):
                    conjuntos[identificador] = dados
            return conjuntos

        return self._cache.get_or_set(("meta", "conjuntos"), carregar)

    def _resolver_conjunto(self, conjunto: str | None) -> tuple[str, int]:
        bruto = (conjunto or CONJUNTO_PADRAO).strip()
        casamento = _RE_CONJUNTO.match(bruto)
        if casamento is None:
            raise ParametroInvalido(
                "conjunto deve ter o formato 'id' ou 'id@versao'.", campo="conjunto"
            )
        identificador = casamento.group(1)
        versao_texto = casamento.group(2)
        definicao = self._conjuntos().get(identificador)
        if definicao is None:
            raise RecursoNaoEncontrado(
                f"Conjunto de folha {identificador!r} desconhecido.", campo="conjunto"
            )
        versao = int(definicao.get("versao", 0))
        if versao_texto is not None and int(versao_texto) != versao:
            raise RecursoNaoEncontrado(
                f"Conjunto {identificador}@{versao_texto} desconhecido; "
                f"a versão publicada é {identificador}@{versao}.",
                campo="conjunto",
            )
        return identificador, versao

    def _validar_competencia(self, competencia: str) -> str:
        if not _RE_COMPETENCIA.match(competencia):
            raise ParametroInvalido(
                "competência deve seguir o formato AAAAMM.", campo="competencia"
            )
        if competencia not in self._competencias_existentes():
            raise RecursoNaoEncontrado(
                f"Competência {competencia} não encontrada.", campo="competencia"
            )
        return competencia

    def _validar_periodo(self, de: str, ate: str) -> tuple[str, str]:
        for campo, valor in (("de", de), ("ate", ate)):
            if not _RE_COMPETENCIA.match(valor):
                raise ParametroInvalido(f"{campo} deve seguir o formato AAAAMM.", campo=campo)
            if valor not in self._competencias_existentes():
                raise RecursoNaoEncontrado(f"Competência {valor} não encontrada.", campo=campo)
        if int(de) > int(ate):
            raise ParametroInvalido("'de' deve ser menor ou igual a 'ate'.", campo="de")
        return de, ate

    def _validar_area(self, area: str | None) -> str | None:
        """Aceita apenas as cinco áreas do mapeamento; desconhecida é 422."""
        if area is None:
            return None
        texto = area.strip()
        if texto not in AREAS:
            raise ParametroInvalido(
                "area deve ser uma das áreas do mapeamento: " + ", ".join(AREAS) + ".",
                campo="area",
            )
        return texto

    def _avisos_area(self, area: str | None) -> list[str]:
        """Sinaliza quando o recorte inclui classificação inferida (`E`/`S`)."""
        if area is not None and area in _areas_com_inferencia():
            return ["area_inclui_classificacao_inferida"]
        return []

    def _filtros_mapeamento(self, area: str | None) -> dict[str, Any]:
        return {"area": area, "mapeamento": _mapeamento_info()}

    def _etl_run_ids(self, competencias: list[str]) -> list[str]:
        if not competencias:
            return []

        def carregar() -> list[str]:
            # O ponteiro `_meta/competencia` é a fonte de verdade do build
            # publicado (D014) e é minúsculo: consultá-lo evita varrer o fato
            # inteiro só para montar o envelope.
            ponteiro = self._settings.parquet_meta_dir / "competencia" / "data.parquet"
            if not ponteiro.exists():
                return []
            valores = [int(c) for c in competencias]
            marcadores = ", ".join("?" for _ in valores)
            linhas = self.session.query(
                f"SELECT DISTINCT etl_run_id FROM read_parquet(?) "
                f"WHERE competencia IN ({marcadores}) ORDER BY etl_run_id",
                [ponteiro.as_posix(), *valores],
            )
            return [str(linha[0]) for linha in linhas if linha[0] is not None]

        chave = ("etl_run_ids", tuple(sorted(competencias)))
        return self._cache.get_or_set(chave, carregar)

    def _envelope(
        self,
        competencias: list[str],
        conjunto: tuple[str, int] | None,
        filtros: dict[str, Any],
        limitacoes: list[str],
    ) -> Envelope:
        competencias = sorted(competencias)
        return Envelope(
            fontes=[f"ArquivoTC{c}.csv" for c in competencias],
            competencias=competencias,
            conjunto=(EnvelopeConjunto(id=conjunto[0], versao=conjunto[1]) if conjunto else None),
            etl_run_ids=self._etl_run_ids(competencias),
            gerado_em=_agora(),
            filtros=filtros,
            limitacoes=limitacoes,
        )

    # --------------------------------------------------------------- 1) resumo
    @_resiliente
    def resumo(
        self, competencia: str, conjunto: str | None, area: str | None = None
    ) -> ResumoResponse:
        """Agregados de uma competência no conjunto declarado (rota agregada)."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        area = self._validar_area(area)
        chave = ("resumo", competencia, conjunto_id, conjunto_versao, area)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_resumo(competencia, conjunto_id, conjunto_versao, area),
        )

    def _calcular_resumo(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        area: str | None = None,
    ) -> ResumoResponse:
        sql = f"""
            SELECT count(*) AS registros,
                   count(DISTINCT matricula) AS matriculas_distintas,
                   COALESCE(sum(valor_bruto), 0) AS soma_bruto,
                   COALESCE(sum(valor_liquido), 0) AS soma_liquido,
                   avg(valor_bruto) AS media_bruta,
                   min(valor_bruto) AS minimo_bruto,
                   max(valor_bruto) AS maximo_bruto,
                   count(*) FILTER (WHERE valor_liquido < 0) AS liquido_negativo,
                   count(*) FILTER (WHERE multiplos_registros) AS chave_multipla,
                   quantile_cont(valor_bruto, [0.5, 0.75, 0.9, 0.95, 0.99]) AS quantis
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?{_condicao_area(area)}
        """
        linha = self.session.query(sql, [conjunto_id, conjunto_versao, int(competencia)])[0]
        quantis = list(linha[9] or [None] * 5)
        while len(quantis) < 5:
            quantis.append(None)

        avisos: list[str] = []
        if int(linha[0]) == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")
        avisos.extend(self._avisos_area(area))

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                **self._filtros_mapeamento(area),
            },
            [
                (
                    "registros são linhas de pagamento, não pessoas; matrícula distinta "
                    "não identifica pessoa (D025)."
                ),
                (
                    "multiplicidade de chave de negócio é preservada e contada, nunca "
                    "consolidada (D027)."
                ),
                "duplicidades exatas não foram consolidadas (política 'preservar').",
                (
                    "bruto e líquido são valores oficiais independentes; a soma dos "
                    "descontos não reproduz o líquido (D034)."
                ),
                "líquido negativo é valor válido da fonte e apenas contabilizado (D048).",
                "tipo de folha é domínio aberto; o conjunto declarado define o recorte (D026).",
            ],
        )
        return ResumoResponse(
            competencia=competencia,
            registros=int(linha[0]),
            matriculas_distintas=int(linha[1]),
            soma_bruto=_money(linha[2]) or "0",
            soma_liquido=_money(linha[3]) or "0",
            media_bruta=_money(linha[4]) or "0",
            mediana_bruta=_money(quantis[0]),
            p75_bruta=_money(quantis[1]),
            p90_bruta=_money(quantis[2]),
            p95_bruta=_money(quantis[3]),
            p99_bruta=_money(quantis[4]),
            minimo_bruto=_money(linha[5]),
            maximo_bruto=_money(linha[6]),
            registros_liquido_negativo=int(linha[7]),
            registros_chave_multipla=int(linha[8]),
            envelope=envelope,
            avisos=avisos,
        )

    # ---------------------------------------------------------------- 2) série
    @_resiliente
    def serie(
        self,
        conjunto: str | None,
        metrica: str,
        de: str,
        ate: str,
        area: str | None = None,
    ) -> SerieResponse:
        """Série por competência para uma métrica e um conjunto."""
        if metrica not in METRICAS_SERIE:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        de, ate = self._validar_periodo(de, ate)
        area = self._validar_area(area)
        chave = ("serie", conjunto_id, conjunto_versao, metrica, de, ate, area)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_serie(
                conjunto_id, conjunto_versao, metrica, de, ate, area
            ),
        )

    def _calcular_serie(
        self,
        conjunto_id: str,
        conjunto_versao: int,
        metrica: str,
        de: str,
        ate: str,
        area: str | None = None,
    ) -> SerieResponse:
        expressao, monetaria = METRICAS_SERIE[metrica]
        sql = f"""
            SELECT competencia, {expressao} AS valor
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ?
               AND competencia BETWEEN ? AND ?{_condicao_area(area)}
             GROUP BY competencia
             ORDER BY competencia
        """
        linhas = self.session.query(sql, [conjunto_id, conjunto_versao, int(de), int(ate)])
        pontos = [
            SeriePonto(
                competencia=_competencia_str(linha[0]),
                valor=_money(linha[1]) if monetaria else int(linha[1]),
            )
            for linha in linhas
        ]
        competencias = [ponto.competencia for ponto in pontos]
        avisos = self._avisos_area(area)
        if not pontos:
            avisos.insert(0, f"sem_registros:{conjunto_id}@{conjunto_versao}")
        envelope = self._envelope(
            competencias,
            (conjunto_id, conjunto_versao),
            {
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "metrica": metrica,
                "de": de,
                "ate": ate,
                **self._filtros_mapeamento(area),
            },
            [
                (
                    "meses sem publicação não aparecem na série; nenhum valor é "
                    "interpolado ou imputado."
                ),
                "multiplicidade de chave de negócio é preservada; não há consolidação (D027).",
                "a comparação entre competências só é válida dentro do mesmo conjunto (D026).",
            ],
        )
        return SerieResponse(metrica=metrica, pontos=pontos, envelope=envelope, avisos=avisos)

    # ---------------------------------------------------------- 3) distribuição
    @_resiliente
    def distribuicao(
        self, competencia: str, conjunto: str | None, faixas: str | None
    ) -> DistribuicaoResponse:
        """Faixas de valor bruto e percentis de uma competência."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        definicoes, rotulos = self._parse_faixas(faixas)
        chave = ("distribuicao", competencia, conjunto_id, conjunto_versao, tuple(rotulos))
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_distribuicao(
                competencia, conjunto_id, conjunto_versao, definicoes, rotulos
            ),
        )

    def _parse_faixas(
        self, faixas: str | None
    ) -> tuple[list[tuple[Decimal, Decimal | None]], list[str]]:
        texto = (faixas or FAIXAS_PADRAO).strip()
        tokens = [token.strip() for token in texto.split(",")]
        if not texto or any(not token for token in tokens):
            raise ParametroInvalido(
                "faixas deve ser uma lista 'min-max' ou 'min+' separada por vírgulas.",
                campo="faixas",
            )
        if len(tokens) > MAX_FAIXAS:
            raise ParametroInvalido(f"no máximo {MAX_FAIXAS} faixas por consulta.", campo="faixas")
        definicoes: list[tuple[Decimal, Decimal | None]] = []
        for token in tokens:
            fechada = _RE_FAIXA_FECHADA.match(token)
            if fechada is not None:
                minimo = Decimal(fechada.group(1))
                maximo = Decimal(fechada.group(2))
                if minimo < 0 or maximo < 0:
                    raise ParametroInvalido(
                        f"faixa não admite valores negativos: {token!r}.", campo="faixas"
                    )
                if minimo >= maximo:
                    raise ParametroInvalido(
                        f"faixa com mínimo maior ou igual ao máximo: {token!r}.",
                        campo="faixas",
                    )
                definicoes.append((minimo, maximo))
                continue
            aberta = _RE_FAIXA_ABERTA.match(token)
            if aberta is not None:
                definicoes.append((Decimal(aberta.group(1)), None))
                continue
            raise ParametroInvalido(
                f"faixa inválida: {token!r}. Use 'min-max' ou 'min+'.", campo="faixas"
            )
        return definicoes, tokens

    def _calcular_distribuicao(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        definicoes: list[tuple[Decimal, Decimal | None]],
        rotulos: list[str],
    ) -> DistribuicaoResponse:
        condicoes: list[str] = []
        parametros: list[Any] = [conjunto_id, conjunto_versao, int(competencia)]
        for minimo, maximo in definicoes:
            if maximo is None:
                condicoes.append("count(*) FILTER (WHERE valor_bruto >= ?)")
                parametros.append(minimo)
            else:
                condicoes.append("count(*) FILTER (WHERE valor_bruto >= ? AND valor_bruto < ?)")
                parametros.extend([minimo, maximo])
        sql = f"""
            WITH base AS (
                SELECT valor_bruto
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
            )
            SELECT count(*) AS total,
                   {", ".join(condicoes)},
                   quantile_cont(valor_bruto, [0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99])
                       AS quantis
              FROM base
        """
        linha = self.session.query(sql, parametros)[0]
        total = int(linha[0])
        quantis = list(linha[-1] or [None] * 7)
        while len(quantis) < 7:
            quantis.append(None)

        faixas = []
        for indice, (minimo, maximo) in enumerate(definicoes):
            registros = int(linha[1 + indice])
            faixas.append(
                FaixaDistribuicao(
                    rotulo=rotulos[indice],
                    minimo=_money(minimo),
                    maximo=_money(maximo),
                    registros=registros,
                    participacao=round(registros / total, 6) if total else 0.0,
                )
            )

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "faixas": rotulos,
            },
            [
                ("faixas e percentis são calculados por registro de pagamento, não por pessoa."),
                (
                    "faixas fornecidas pelo usuário não precisam cobrir todo o "
                    "intervalo; a participação usa o total da competência."
                ),
                "percentis usam quantile_cont do DuckDB sobre o valor bruto.",
            ],
        )
        return DistribuicaoResponse(
            faixas=faixas,
            percentis=PercentisDistribuicao(
                p10=_money(quantis[0]),
                p25=_money(quantis[1]),
                p50=_money(quantis[2]),
                p75=_money(quantis[3]),
                p90=_money(quantis[4]),
                p95=_money(quantis[5]),
                p99=_money(quantis[6]),
            ),
            envelope=envelope,
            avisos=[],
        )

    # -------------------------------------------------------------- 4) ranking
    @_resiliente
    def ranking(
        self,
        competencia: str,
        conjunto: str | None,
        limite: int,
        ordem: str,
        area: str | None = None,
    ) -> RankingResponse:
        """Porta detalhada (D023): registros individuais, uso apenas local."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if ordem not in _ORDEM_RANKING:
            raise ParametroInvalido(f"ordem desconhecida: {ordem!r}.", campo="ordem")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        area = self._validar_area(area)
        chave = ("ranking", competencia, conjunto_id, conjunto_versao, limite, ordem, area)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_ranking(
                competencia, conjunto_id, conjunto_versao, limite, ordem, area
            ),
        )

    def _calcular_ranking(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        limite: int,
        ordem: str,
        area: str | None = None,
    ) -> RankingResponse:
        ordenacao = _ORDEM_RANKING[ordem]
        sql = f"""
            SELECT nome, matricula, sigla_ua, tipo_folha,
                   valor_bruto, valor_liquido, registros_na_chave
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?{_condicao_area(area)}
             ORDER BY {ordenacao}, source_line
             LIMIT ?
        """
        linhas = self.session.query(
            sql, [conjunto_id, conjunto_versao, int(competencia), int(limite)]
        )
        itens = [
            RankingItem(
                posicao=posicao,
                nome=str(linha[0]),
                matricula=str(linha[1]),
                sigla_ua=str(linha[2]),
                tipo_folha=str(linha[3]),
                valor_bruto=_money(linha[4]) or "0",
                valor_liquido=_money(linha[5]) or "0",
                registros_na_chave=int(linha[6]),
            )
            for posicao, linha in enumerate(linhas, start=1)
        ]
        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "limite": limite,
                "ordem": ordem,
                **self._filtros_mapeamento(area),
            },
            [
                (
                    "PORTA DETALHADA (D023): expõe nome e matrícula. Uso apenas local; "
                    "não deve ser consumida pelo Rio Copilot nem por exportações agregadas."
                ),
                (
                    "um item é um registro de pagamento; a mesma matrícula pode aparecer "
                    "em mais de uma posição (multiplicidade de chave preservada, D027)."
                ),
                (
                    "posição é ordenação por valor bruto dentro da competência e do "
                    "conjunto; não é ranking de pessoas."
                ),
            ],
        )
        return RankingResponse(
            itens=itens, envelope=envelope, avisos=self._avisos_area(area)
        )

    # -------------------------------------------------------- 5) concentração
    @_resiliente
    def concentracao(self, competencia: str, conjunto: str | None) -> ConcentracaoResponse:
        """Participação populacional, maiores registros, Gini e Lorenz (grão: registro)."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        chave = ("concentracao", competencia, conjunto_id, conjunto_versao)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_concentracao(competencia, conjunto_id, conjunto_versao),
        )

    def _calcular_concentracao(
        self, competencia: str, conjunto_id: str, conjunto_versao: int
    ) -> ConcentracaoResponse:
        parametros = [conjunto_id, conjunto_versao, int(competencia)]
        # Uma única leitura/ordenação serve percentis, as duas famílias de top N,
        # o Gini e a curva de Lorenz. Nenhuma consulta por faixa (sem N+1).
        sql = """
            WITH base AS (
                SELECT valor_bruto, matricula, sigla_ua, tipo_folha, source_line
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
            ),
            tot AS (
                SELECT sum(valor_bruto) AS total,
                       count(*) AS n,
                       quantile_cont(valor_bruto, 0.99) AS p99,
                       quantile_cont(valor_bruto, 0.95) AS p95,
                       quantile_cont(valor_bruto, 0.90) AS p90
                  FROM base
            ),
            ranked AS (
                SELECT valor_bruto,
                       row_number() OVER (
                           ORDER BY valor_bruto, matricula, sigla_ua, tipo_folha, source_line
                       ) AS rn,
                       sum(valor_bruto) OVER (
                           ORDER BY valor_bruto, matricula, sigla_ua, tipo_folha, source_line
                           ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                       ) AS cum
                  FROM base
            ),
            agregados AS (
                SELECT t.total,
                       t.n,
                       COALESCE(
                           sum(r.valor_bruto) FILTER (WHERE r.valor_bruto >= t.p99), 0
                       ) AS soma_pop_top1,
                       COALESCE(
                           sum(r.valor_bruto) FILTER (WHERE r.valor_bruto >= t.p95), 0
                       ) AS soma_pop_top5,
                       COALESCE(
                           sum(r.valor_bruto) FILTER (WHERE r.valor_bruto >= t.p90), 0
                       ) AS soma_pop_top10,
                       count(*) FILTER (WHERE r.valor_bruto >= t.p99) AS n_pop_top1,
                       count(*) FILTER (WHERE r.valor_bruto >= t.p95) AS n_pop_top5,
                       count(*) FILTER (WHERE r.valor_bruto >= t.p90) AS n_pop_top10,
                       COALESCE(max(r.valor_bruto), 0) AS maior_registro,
                       COALESCE(
                           sum(r.valor_bruto) FILTER (WHERE r.rn > t.n - 5), 0
                       ) AS soma_reg_top5,
                       COALESCE(
                           sum(r.valor_bruto) FILTER (WHERE r.rn > t.n - 10), 0
                       ) AS soma_reg_top10,
                       COALESCE(
                           sum((2 * r.rn - t.n - 1) * r.valor_bruto), 0
                       ) AS numerador
                  FROM tot AS t
                  LEFT JOIN ranked AS r ON TRUE
                 GROUP BY t.total, t.n, t.p99, t.p95, t.p90
            ),
            pontos AS (
                SELECT 0 AS i,
                       CAST(0 AS DOUBLE) AS fracao_populacao,
                       CAST(0 AS DOUBLE) AS fracao_renda
                UNION ALL
                SELECT g.i,
                       g.i / 100.0,
                       (
                           SELECT cum FROM ranked
                            WHERE rn = greatest(
                                1,
                                CAST(ceil(g.i * (SELECT n FROM tot) / 100.0) AS BIGINT)
                            )
                       ) / (SELECT total FROM tot)
                  FROM generate_series(1, 100) AS g(i)
            )
            SELECT a.total, a.n,
                   a.soma_pop_top1, a.soma_pop_top5, a.soma_pop_top10,
                   a.n_pop_top1, a.n_pop_top5, a.n_pop_top10,
                   a.maior_registro,
                   a.soma_reg_top5, a.soma_reg_top10,
                   a.numerador,
                   p.i, p.fracao_populacao, p.fracao_renda
              FROM agregados AS a CROSS JOIN pontos AS p
             ORDER BY p.i
        """
        linhas = self.session.query(sql, parametros)
        linha = linhas[0]
        total = linha[0] or Decimal(0)
        n = int(linha[1])

        avisos: list[str] = []
        if n == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")
        gini = float(linha[11]) / (n * float(total)) if n > 0 and float(total) > 0 else 0.0

        lorenz: list[LorenzPonto] = []
        if n > 0 and float(total) > 0:
            lorenz = [
                LorenzPonto(
                    fracao_populacao=round(float(ponto[13]), 6),
                    fracao_renda=round(float(ponto[14]), 6),
                )
                for ponto in linhas
            ]

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
            },
            [
                (
                    "a unidade é registro de pagamento, não pessoa: uma pessoa com "
                    "múltiplos vínculos ou registros pode aparecer mais de uma vez (D023/D025)."
                ),
                (
                    "top1_pct/top5_pct/top10_pct são participação populacional: soma dos "
                    "registros com valor bruto >= p99/p95/p90 dividida pela soma total. "
                    "Empates no limiar entram inteiros, então a fração de registros "
                    "incluída pode não ser exatamente 1%/5%/10%."
                ),
                (
                    "maior_registro_pct/top5_registros_pct/top10_registros_pct medem os "
                    "maiores registros individuais; não são percentual da população."
                ),
                (
                    "Gini e Lorenz usam registros ordenados por valor bruto; não "
                    "representam desigualdade entre pessoas."
                ),
                "concentração de registros não implica irregularidade (AGENTS.md §4).",
            ],
        )
        return ConcentracaoResponse(
            base="registros",
            rotulo_semantica="participacao_populacional",
            n=n,
            n_registros_base=n,
            top1_pct=_pct(linha[2], total),
            top5_pct=_pct(linha[3], total),
            top10_pct=_pct(linha[4], total),
            n_registros_top1=int(linha[5]),
            n_registros_top5=int(linha[6]),
            n_registros_top10=int(linha[7]),
            maior_registro_pct=_pct(linha[8], total),
            top5_registros_pct=_pct(linha[9], total),
            top10_registros_pct=_pct(linha[10], total),
            gini=round(gini, 6),
            lorenz=lorenz,
            envelope=envelope,
            avisos=avisos,
        )

    # ---------------------------------------------------------- 6) composição
    @_resiliente
    def composicao(self, competencia: str) -> ComposicaoResponse:
        """Todos os tipos de folha da competência, cada um com seu conjunto."""
        competencia = self._validar_competencia(competencia)
        chave = ("composicao", competencia)
        return self._cache.get_or_set(chave, lambda: self._calcular_composicao(competencia))

    def _calcular_composicao(self, competencia: str) -> ComposicaoResponse:
        linhas = self.session.query(
            """
            SELECT tipo_folha, count(*) AS registros,
                   COALESCE(sum(valor_bruto), 0) AS soma_bruto
              FROM v_pagamento
             WHERE competencia = ?
             GROUP BY tipo_folha
             ORDER BY soma_bruto DESC, tipo_folha
            """,
            [int(competencia)],
        )
        membros = self.session.query(
            """
            SELECT DISTINCT tipo_folha, conjunto_id, conjunto_versao
              FROM v_folha_conjunto
             WHERE competencia = ?
             ORDER BY conjunto_versao, conjunto_id, tipo_folha
            """,
            [int(competencia)],
        )
        conjunto_por_tipo: dict[str, str] = {}
        avisos: list[str] = []
        for tipo, conjunto_id, _versao in membros:
            if tipo in conjunto_por_tipo:
                if conjunto_por_tipo[tipo] != conjunto_id:
                    avisos.append(f"tipo_em_multiplos_conjuntos:{tipo}")
                continue
            conjunto_por_tipo[tipo] = str(conjunto_id)

        total = sum((linha[2] for linha in linhas), Decimal(0))
        tipos = [
            ComposicaoTipo(
                tipo_folha=str(linha[0]),
                registros=int(linha[1]),
                soma_bruto=_money(linha[2]) or "0",
                participacao=_pct(linha[2], total),
                conjunto_id=conjunto_por_tipo.get(str(linha[0])),
            )
            for linha in linhas
        ]
        competencias = [competencia] if linhas else []
        envelope = self._envelope(
            competencias,
            None,
            {"competencia": competencia},
            [
                (
                    "a rota cruza todos os tipos da competência; o conjunto aplicável "
                    "aparece em cada item (D026/D049)."
                ),
                (
                    "participação é a fração do valor bruto total da competência, não "
                    "do número de registros."
                ),
                (
                    "não há classificação semântica dos tipos: 'complementos' é partição "
                    "por exclusão (D049)."
                ),
                (
                    "somar tipos de naturezas diferentes só é válido com a sobreposição "
                    "declarada; aqui nenhum total entre tipos é apresentado."
                ),
            ],
        )
        return ComposicaoResponse(tipos=tipos, envelope=envelope, avisos=avisos)

    # ----------------------------------------------------- 7) evolução por tipo
    @_resiliente
    def evolucao_tipo(self, de: str, ate: str, tipos: str, metrica: str) -> EvolucaoTipoResponse:
        """Série de até cinco tipos de folha no período."""
        de, ate = self._validar_periodo(de, ate)
        if metrica not in METRICAS_EVOLUCAO:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        lista = self._parse_tipos(tipos)
        chave = ("evolucao-tipo", de, ate, tuple(lista), metrica)
        return self._cache.get_or_set(
            chave, lambda: self._calcular_evolucao(de, ate, lista, metrica)
        )

    def _parse_tipos(self, tipos: str) -> list[str]:
        tokens = [token.strip() for token in (tipos or "").split(",")]
        if not tokens or any(not token for token in tokens):
            raise ParametroInvalido(
                "tipos deve ser uma lista de tipos separada por vírgulas.", campo="tipos"
            )
        unicos: list[str] = []
        for token in tokens:
            if token not in unicos:
                unicos.append(token)
        if len(unicos) > 5:
            raise ParametroInvalido("no máximo 5 tipos por chamada.", campo="tipos")
        return unicos

    def _calcular_evolucao(
        self, de: str, ate: str, tipos: list[str], metrica: str
    ) -> EvolucaoTipoResponse:
        expressao, monetaria = METRICAS_EVOLUCAO[metrica]
        marcadores = ", ".join("?" for _ in tipos)
        sql = f"""
            SELECT competencia, tipo_folha, {expressao} AS valor
              FROM v_pagamento
             WHERE competencia BETWEEN ? AND ?
               AND tipo_folha IN ({marcadores})
             GROUP BY competencia, tipo_folha
             ORDER BY competencia, tipo_folha
        """
        linhas = self.session.query(sql, [int(de), int(ate), *tipos])
        por_tipo: dict[str, list[SeriePonto]] = {tipo: [] for tipo in tipos}
        for competencia, tipo, valor in linhas:
            por_tipo.setdefault(str(tipo), []).append(
                SeriePonto(
                    competencia=_competencia_str(competencia),
                    valor=_money(valor) if monetaria else int(valor),
                )
            )
        series = [
            EvolucaoTipoSerie(tipo_folha=tipo, pontos=por_tipo.get(tipo, [])) for tipo in tipos
        ]
        avisos = [f"tipo_sem_dados:{tipo}" for tipo in tipos if not por_tipo.get(tipo)]
        competencias = sorted({ponto.competencia for serie in series for ponto in serie.pontos})
        envelope = self._envelope(
            competencias,
            None,
            {"de": de, "ate": ate, "tipos": tipos, "metrica": metrica},
            [
                (
                    "a rota compara tipos do domínio aberto; não afirma que tenham a "
                    "mesma natureza (D026/D041)."
                ),
                (
                    "o conjunto aplicável a cada tipo não é somado entre si; use "
                    "folha_mensal ou complementos para um recorte declarado."
                ),
                "meses sem publicação não aparecem; nenhum valor é interpolado.",
            ],
        )
        return EvolucaoTipoResponse(series=series, envelope=envelope, avisos=avisos)

    # ---------------------------------------------- 7b) recorte por órgão (D053)
    @_resiliente
    def orgaos(self, competencia: str, conjunto: str | None) -> OrgaosResponse:
        """Agregado por órgão na competência, com cobertura do mapeamento."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        chave = ("orgaos", competencia, conjunto_id, conjunto_versao)
        return self._cache.get_or_set(
            chave, lambda: self._calcular_orgaos(competencia, conjunto_id, conjunto_versao)
        )

    def _prefixos_da_competencia(
        self, competencia: str, conjunto_id: str, conjunto_versao: int
    ) -> list[tuple[str, int]]:
        """Contagem por prefixo de `SIGLA_UA` na competência (≤ 226 linhas)."""
        sql = f"""
            SELECT {_PREFIXO_SQL} AS prefixo, count(*) AS registros
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
             GROUP BY 1
        """
        linhas = self.session.query(
            sql, [conjunto_id, conjunto_versao, int(competencia)]
        )
        return [(str(prefixo), int(registros)) for prefixo, registros in linhas]

    @staticmethod
    def _cobertura(prefixos: list[tuple[str, int]]) -> CoberturaMapeamento:
        contagens = {
            "mapeado_alta": 0,
            "mapeado_media": 0,
            "inferido": 0,
            "nao_mapeado": 0,
        }
        for prefixo, registros in prefixos:
            contagens[_categoria_cobertura(prefixo)] += registros
        return CoberturaMapeamento(
            **contagens,
            registros_total=sum(contagens.values()),
        )

    @staticmethod
    def _meta_dos_prefixos(
        prefixos: list[tuple[str, int]],
    ) -> dict[str, Orgao]:
        """Metadados por órgão considerando apenas os prefixos presentes.

        Evita reportar confiança alta vinda de um prefixo que não contribuiu:
        se só `PG` (média) aparece, o item PGM é `media` mesmo que exista
        `FUNPREVI (PGM)` com confiança alta em outra competência.
        """
        meta: dict[str, Orgao] = {}
        for prefixo, _registros in prefixos:
            mapeado = mapear(prefixo)
            orgao_id = mapeado.orgao.id if mapeado.mapeado else "NAO-MAPEADO"
            orgao = mapeado.orgao if mapeado.mapeado else mapear("").orgao
            atual = meta.get(orgao_id)
            if atual is None or _peso_orgao(orgao) < _peso_orgao(atual):
                meta[orgao_id] = orgao
        return meta

    def _calcular_orgaos(
        self, competencia: str, conjunto_id: str, conjunto_versao: int
    ) -> OrgaosResponse:
        # CASE code-owned: cada prefixo conhecido vira um órgão; o resto cai em
        # NAO-MAPEADO. `count(DISTINCT matricula)` é por órgão, nunca somado
        # entre prefixos (evita contar a mesma matrícula duas vezes).
        sql = f"""
            SELECT {_orgao_case_sql()} AS orgao_id,
                   count(*) AS registros,
                   count(DISTINCT matricula) AS matriculas_distintas,
                   COALESCE(sum(valor_bruto), 0) AS soma_bruto
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
             GROUP BY 1
        """
        linhas = self.session.query(
            sql, [conjunto_id, conjunto_versao, int(competencia)]
        )
        prefixos = self._prefixos_da_competencia(
            competencia, conjunto_id, conjunto_versao
        )
        meta_por_orgao = self._meta_dos_prefixos(prefixos)
        total_soma = sum((linha[3] for linha in linhas), Decimal(0))
        itens: list[OrgaoItem] = []
        for orgao_id, registros, matriculas, soma in linhas:
            meta = meta_por_orgao.get(str(orgao_id))
            if meta is None:  # pragma: no cover - CASE só devolve ids do módulo
                continue
            participacao = (
                round(float(soma) / float(total_soma), 6) if total_soma else 0.0
            )
            itens.append(
                OrgaoItem(
                    orgao_id=str(orgao_id),
                    orgao=meta.nome,
                    area=meta.area,
                    confianca=meta.confianca,
                    inferida=meta.inferida,
                    registros=int(registros),
                    matriculas_distintas=int(matriculas),
                    soma_bruto=_money(soma) or "0",
                    participacao=participacao,
                )
            )
        itens.sort(key=lambda item: (-item.registros, item.orgao_id))
        cobertura = self._cobertura(prefixos)

        avisos: list[str] = []
        if cobertura.registros_total == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")
        if cobertura.nao_mapeado:
            avisos.append(f"nao_mapeado_registros:{cobertura.nao_mapeado}")
        if cobertura.inferido:
            avisos.append(f"classificacao_inferida_registros:{cobertura.inferido}")

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "mapeamento": _mapeamento_info(),
            },
            [
                (
                    "o mapeamento é por prefixo de SIGLA_UA, versionado e com confiança "
                    "explícita; prefixos sem evidência ficam em 'Não classificado' (D053)."
                ),
                (
                    "as classificações inferidas de 'E' (rede escolar) e 'S' (rede de saúde) "
                    "são plausíveis, mas não são fato documentado e aparecem com inferida=true."
                ),
                (
                    "SIGLA_UA mede lotação em UA, não força de trabalho do órgão; a mesma "
                    "unidade pode aparecer em mais de um órgão."
                ),
                (
                    "matrícula distinta não identifica pessoa; registros são linhas de "
                    "pagamento e a multiplicidade de chave é preservada (D025/D027)."
                ),
                (
                    "participação é a fração da soma bruta da competência no conjunto "
                    "declarado, calculada com todos os órgãos, inclusive NAO-MAPEADO."
                ),
                "volume ou concentração em um órgão não é irregularidade (AGENTS.md §4).",
            ],
        )
        return OrgaosResponse(
            competencia=competencia,
            orgaos=itens,
            cobertura=cobertura,
            mapeamento=MapeamentoInfo(id="mapeamento_ua", versao=MAPEAMENTO_VERSION),
            envelope=envelope,
            avisos=avisos,
        )

    @_resiliente
    def evolucao_orgao(
        self,
        de: str,
        ate: str,
        conjunto: str | None,
        metrica: str,
        orgaos: str,
    ) -> EvolucaoOrgaoResponse:
        """Séries paralelas de até cinco órgãos no período."""
        if metrica not in METRICAS_EVOLUCAO:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        de, ate = self._validar_periodo(de, ate)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        lista = self._parse_orgaos(orgaos)
        chave = (
            "evolucao-orgao",
            conjunto_id,
            conjunto_versao,
            metrica,
            de,
            ate,
            tuple(lista),
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_evolucao_orgao(
                de, ate, conjunto_id, conjunto_versao, metrica, lista
            ),
        )

    def _parse_orgaos(self, orgaos: str) -> list[str]:
        tokens = [token.strip() for token in (orgaos or "").split(",")]
        if not tokens or any(not token for token in tokens):
            raise ParametroInvalido(
                "orgaos deve ser uma lista de identificadores separada por vírgulas.",
                campo="orgaos",
            )
        unicos: list[str] = []
        for token in tokens:
            if _RE_ORGAO_ID.match(token) is None:
                raise ParametroInvalido(
                    f"identificador de órgão inválido: {token!r}.", campo="orgaos"
                )
            if token not in unicos:
                unicos.append(token)
        if len(unicos) > 5:
            raise ParametroInvalido("no máximo 5 órgãos por chamada.", campo="orgaos")
        return unicos

    def _calcular_evolucao_orgao(
        self,
        de: str,
        ate: str,
        conjunto_id: str,
        conjunto_versao: int,
        metrica: str,
        orgaos: list[str],
    ) -> EvolucaoOrgaoResponse:
        expressao, monetaria = METRICAS_EVOLUCAO[metrica]
        # Agrega por competência e prefixo (≤ 226 grupos): a soma por órgão é
        # feita em Decimal no Python, sem consolidar matrícula nem chave.
        sql = f"""
            SELECT competencia,
                   {_PREFIXO_SQL} AS prefixo,
                   {expressao} AS valor
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ?
               AND competencia BETWEEN ? AND ?
             GROUP BY 1, 2
             ORDER BY 1
        """
        linhas = self.session.query(
            sql, [conjunto_id, conjunto_versao, int(de), int(ate)]
        )
        por_orgao: dict[str, dict[str, Any]] = {orgao_id: {} for orgao_id in orgaos}
        for competencia, prefixo, valor in linhas:
            mapeado = mapear(str(prefixo))
            orgao_id = mapeado.orgao.id if mapeado.mapeado else "NAO-MAPEADO"
            if orgao_id not in por_orgao:
                continue
            competencia_texto = _competencia_str(competencia)
            atual = por_orgao[orgao_id].get(competencia_texto)
            if monetaria:
                valor_decimal = valor if isinstance(valor, Decimal) else Decimal(str(valor))
                por_orgao[orgao_id][competencia_texto] = (
                    atual or Decimal(0)
                ) + valor_decimal
            else:
                por_orgao[orgao_id][competencia_texto] = int(atual or 0) + int(valor)

        series: list[EvolucaoOrgaoSerie] = []
        avisos: list[str] = []
        for orgao_id in orgaos:
            meta = _meta_orgao(orgao_id)
            if meta is None:
                avisos.append(f"orgao_desconhecido:{orgao_id}")
                nome, area, inferida = orgao_id, "Não classificado", False
            else:
                nome, area, inferida = meta.nome, meta.area, meta.inferida
            valores = por_orgao[orgao_id]
            if not valores:
                avisos.append(f"orgao_sem_dados:{orgao_id}")
            pontos = [
                SeriePonto(
                    competencia=competencia,
                    valor=_money(valor) if monetaria else int(valor),
                )
                for competencia, valor in sorted(valores.items())
            ]
            series.append(
                EvolucaoOrgaoSerie(
                    orgao_id=orgao_id,
                    orgao=nome,
                    area=area,
                    inferida=inferida,
                    pontos=pontos,
                )
            )

        competencias = sorted(
            {ponto.competencia for serie in series for ponto in serie.pontos}
        )
        envelope = self._envelope(
            competencias,
            (conjunto_id, conjunto_versao),
            {
                "de": de,
                "ate": ate,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "metrica": metrica,
                "orgaos": orgaos,
                "mapeamento": _mapeamento_info(),
            },
            [
                (
                    "as séries são paralelas e não devem ser somadas entre órgãos: a "
                    "mesma matrícula pode ter mais de um vínculo e a chave não é "
                    "consolidada (D025/D027)."
                ),
                (
                    "órgão sem dados no período devolve série vazia com aviso; nenhum "
                    "zero é inventado e nenhum mês é interpolado."
                ),
                (
                    "o mapeamento é por prefixo de SIGLA_UA e inclui classificação "
                    "inferida ('E'/'S') quando a área correspondente é usada (D053)."
                ),
                "valor elevado não é irregularidade (AGENTS.md §4).",
            ],
        )
        return EvolucaoOrgaoResponse(series=series, envelope=envelope, avisos=avisos)

    # ------------------------------------------------- 8) supersalários (agregada)
    @_resiliente
    def supersalarios(
        self,
        competencia: str,
        conjunto: str | None,
        faixas: str | None,
        area: str | None = None,
    ) -> SupersalariosResponse:
        """Faixas absolutas de valor bruto e recorrência na série do conjunto."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        limites = self._parse_limites_supersalario(faixas)
        area = self._validar_area(area)
        chave = (
            "supersalarios",
            competencia,
            conjunto_id,
            conjunto_versao,
            tuple(limites),
            area,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_supersalarios(
                competencia, conjunto_id, conjunto_versao, limites, area
            ),
        )

    def _parse_limites_supersalario(self, faixas: str | None) -> list[Decimal]:
        texto = (faixas or ",".join(str(int(v)) for v in FAIXAS_SUPERSALARIO_PADRAO)).strip()
        tokens = [token.strip() for token in texto.split(",")]
        if not texto or any(not token for token in tokens):
            raise ParametroInvalido(
                "faixas deve ser uma lista de valores absolutos separada por vírgulas.",
                campo="faixas",
            )
        if len(tokens) > MAX_LIMITES_SUPERSALARIO:
            raise ParametroInvalido(
                f"no máximo {MAX_LIMITES_SUPERSALARIO} limites por consulta.", campo="faixas"
            )
        limites: list[Decimal] = []
        for token in tokens:
            if _RE_LIMITE.match(token) is None:
                raise ParametroInvalido(
                    f"limite inválido: {token!r}. Use um valor absoluto como 20000 ou 20000.50.",
                    campo="faixas",
                )
            valor = Decimal(token)
            if valor <= 0 or valor > Decimal(1000000000):
                raise ParametroInvalido(
                    f"limite fora do intervalo permitido: {token!r}.", campo="faixas"
                )
            if valor not in limites:
                limites.append(valor)
        return sorted(limites)

    def _calcular_supersalarios(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        limites: list[Decimal],
        area: str | None = None,
    ) -> SupersalariosResponse:
        filtro_area = _condicao_area(area)
        faixa_select: list[str] = []
        faixa_params: list[Any] = []
        for indice, limite in enumerate(limites):
            faixa_select.append(
                f"count(*) FILTER (WHERE valor_bruto >= ?) AS f{indice}_registros"
            )
            faixa_select.append(
                f"count(DISTINCT matricula) FILTER (WHERE valor_bruto >= ?) "
                f"AS f{indice}_matriculas"
            )
            faixa_select.append(
                f"COALESCE(sum(valor_bruto) FILTER (WHERE valor_bruto >= ?), 0) "
                f"AS f{indice}_soma"
            )
            faixa_params.extend([limite, limite, limite])

        sql = f"""
            WITH base AS (
                SELECT matricula, tipo_folha, valor_bruto
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?{filtro_area}
            ),
            tot AS (
                SELECT count(*) AS n, COALESCE(sum(valor_bruto), 0) AS soma_total
                  FROM base
            ),
            faixas AS (
                SELECT {", ".join(faixa_select)} FROM base
            ),
            tipos AS (
                SELECT tipo_folha,
                       count(*) AS registros,
                       count(DISTINCT matricula) AS matriculas_distintas,
                       COALESCE(sum(valor_bruto), 0) AS soma_bruto
                  FROM base
                 WHERE valor_bruto >= ?
                 GROUP BY tipo_folha
            ),
            recorrencia AS (
                SELECT vezes, count(*) AS matriculas
                  FROM (
                        SELECT matricula, count(DISTINCT competencia) AS vezes
                          FROM v_folha_conjunto
                         WHERE conjunto_id = ? AND conjunto_versao = ?
                           AND valor_bruto >= ?{filtro_area}
                         GROUP BY matricula
                  )
                 GROUP BY vezes
            )
            SELECT t.n, t.soma_total,
                   f.*,
                   (
                       SELECT COALESCE(
                           list(struct_pack(
                               tipo_folha := tipo_folha,
                               registros := registros,
                               matriculas_distintas := matriculas_distintas,
                               soma_bruto := soma_bruto
                           ) ORDER BY soma_bruto DESC, tipo_folha),
                           []
                       )
                         FROM tipos
                   ) AS por_tipo,
                   (
                       SELECT COALESCE(
                           list(struct_pack(vezes := vezes, matriculas := matriculas)
                                ORDER BY vezes),
                           []
                       )
                         FROM recorrencia
                   ) AS distribuicao,
                   (SELECT max(vezes) FROM recorrencia) AS maximo,
                   (SELECT COALESCE(sum(matriculas), 0) FROM recorrencia) AS total_matriculas
              FROM tot AS t CROSS JOIN faixas AS f
        """
        parametros = [
            conjunto_id,
            conjunto_versao,
            int(competencia),
            *faixa_params,
            limites[0],
            conjunto_id,
            conjunto_versao,
            limites[0],
        ]
        linha = self.session.query(sql, parametros)[0]
        total = int(linha[0])
        soma_total = linha[1]

        faixas_saida: list[SupersalarioFaixa] = []
        for indice, limite in enumerate(limites):
            registros = int(linha[2 + indice * 3])
            matriculas = int(linha[3 + indice * 3])
            soma = linha[4 + indice * 3]
            limite_texto = _money(limite) or "0"
            faixas_saida.append(
                SupersalarioFaixa(
                    limite=limite_texto,
                    rotulo=f"a_partir_de_{limite_texto}",
                    registros=registros,
                    matriculas_distintas=matriculas,
                    soma_bruto=_money(soma) or "0",
                    participacao_registros=_pct(registros, total),
                    participacao_soma=_pct(soma, soma_total),
                )
            )

        indice_tipos = 2 + len(limites) * 3
        por_tipo = [
            SupersalarioTipo(
                tipo_folha=str(item["tipo_folha"]),
                registros=int(item["registros"]),
                matriculas_distintas=int(item["matriculas_distintas"]),
                soma_bruto=_money(item["soma_bruto"]) or "0",
            )
            for item in (linha[indice_tipos] or [])
        ]
        distribuicao = [
            RecorrenciaFaixa(vezes=int(item["vezes"]), matriculas=int(item["matriculas"]))
            for item in (linha[indice_tipos + 1] or [])
        ]
        maximo = int(linha[indice_tipos + 2]) if linha[indice_tipos + 2] is not None else 0
        total_matriculas = int(linha[indice_tipos + 3] or 0)
        faixa_base = _money(limites[0]) or "0"

        avisos: list[str] = []
        if total == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")
        elif not distribuicao:
            avisos.append(f"sem_recorrencia_acima_da_faixa_base:{faixa_base}")
        avisos.extend(self._avisos_area(area))

        competencias = self._competencias_do_conjunto(conjunto_id, conjunto_versao)
        envelope = self._envelope(
            competencias,
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "faixas": [str(limite) for limite in limites],
                "faixa_base": faixa_base,
                "por_tipo_base": faixa_base,
                "comparacao": "valor_bruto_maior_ou_igual",
                **self._filtros_mapeamento(area),
            },
            [
                (
                    "faixas são filtros analíticos (piso inclusivo, valor_bruto >= limite), "
                    "não limites jurídicos (prompt mestre §9.3)."
                ),
                (
                    "por_tipo usa a menor faixa (faixa_base) como recorte; as demais faixas "
                    "são cumulativas e não devem ser somadas entre si."
                ),
                (
                    "registros são linhas de pagamento, não pessoas; matrícula distinta não "
                    "identifica pessoa e múltiplos vínculos não são consolidados (D025)."
                ),
                (
                    "multiplicidade de chave de negócio e duplicidades exatas são "
                    "preservadas; valores repetidos podem inflar contagens (D027)."
                ),
                (
                    "a recorrência percorre toda a série do conjunto e conta competências "
                    "distintas por matrícula; a distribuição inclui apenas matrículas acima "
                    "da faixa base em ao menos uma competência."
                ),
                "remuneração elevada não é irregularidade (AGENTS.md §4).",
            ],
        )
        return SupersalariosResponse(
            competencia=competencia,
            faixas=faixas_saida,
            por_tipo=por_tipo,
            recorrencia=Recorrencia(
                faixa_base=faixa_base,
                distribuicao=distribuicao,
                maximo=maximo,
                matriculas_acima_alguma_vez=total_matriculas,
            ),
            envelope=envelope,
            avisos=avisos,
        )

    # ----------------------------------------------------- 9) anomalias (agregada)
    @_resiliente
    def anomalias(
        self, competencia: str, conjunto: str | None, metodo: str, limiar: float | None
    ) -> AnomaliasResponse:
        """Outliers de valor bruto por IQR ou z-score, com referência explícita."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if metodo not in LIMIAR_PADRAO:
            raise ParametroInvalido(f"método desconhecido: {metodo!r}.", campo="metodo")
        corte = self._parse_limiar(metodo, limiar)
        chave = ("anomalias", competencia, conjunto_id, conjunto_versao, metodo, corte)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_anomalias(
                competencia, conjunto_id, conjunto_versao, metodo, corte
            ),
        )

    def _parse_limiar(self, metodo: str, limiar: float | None) -> Decimal:
        if limiar is None:
            return LIMIAR_PADRAO[metodo]
        try:
            corte = Decimal(str(limiar))
        except (ArithmeticError, ValueError) as exc:  # pragma: no cover - defensivo
            raise ParametroInvalido("limiar inválido.", campo="limiar") from exc
        if not corte.is_finite() or corte <= 0 or corte > MAX_LIMIAR:
            raise ParametroInvalido(
                f"limiar deve estar entre 0 (exclusivo) e {MAX_LIMIAR}.", campo="limiar"
            )
        return corte

    @staticmethod
    def _faixas_anomalia_sql() -> tuple[list[str], list[Any]]:
        condicoes: list[str] = []
        parametros: list[Any] = []
        for indice, (_rotulo, minimo, maximo) in enumerate(FAIXAS_ANOMALIA_VALOR):
            if maximo is None:
                condicoes.append(
                    f"count(*) FILTER (WHERE valor_bruto >= ?) AS r{indice}"
                )
                condicoes.append(
                    "count(*) FILTER (WHERE (abaixo OR acima) AND valor_bruto >= ?) "
                    f"AS o{indice}"
                )
                parametros.extend([minimo, minimo])
            else:
                condicoes.append(
                    "count(*) FILTER (WHERE valor_bruto >= ? AND valor_bruto < ?) "
                    f"AS r{indice}"
                )
                condicoes.append(
                    "count(*) FILTER (WHERE (abaixo OR acima) "
                    "AND valor_bruto >= ? AND valor_bruto < ?) "
                    f"AS o{indice}"
                )
                parametros.extend([minimo, maximo, minimo, maximo])
        return condicoes, parametros

    def _calcular_anomalias(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        metodo: str,
        limiar: Decimal,
    ) -> AnomaliasResponse:
        if metodo == "iqr":
            limites_sql = (
                "q1 - ? * (q3 - q1) AS limite_inferior, "
                "q3 + ? * (q3 - q1) AS limite_superior"
            )
            parametros_limiar: list[Any] = [limiar, limiar]
        else:
            limites_sql = (
                "media - ? * desvio AS limite_inferior, "
                "media + ? * desvio AS limite_superior"
            )
            parametros_limiar = [limiar, limiar]

        condicoes, parametros_faixas = self._faixas_anomalia_sql()
        sql = f"""
            WITH base AS (
                SELECT valor_bruto, tipo_folha
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
            ),
            stats AS (
                SELECT count(*) AS n,
                       quantile_cont(valor_bruto, 0.25) AS q1,
                       quantile_cont(valor_bruto, 0.75) AS q3,
                       avg(valor_bruto) AS media,
                       stddev_pop(valor_bruto) AS desvio
                  FROM base
            ),
            lim AS (
                SELECT n, q1, q3, media, desvio,
                       {limites_sql}
                  FROM stats
            ),
            marcado AS (
                SELECT b.valor_bruto, b.tipo_folha,
                       l.n, l.q1, l.q3, l.media, l.desvio,
                       l.limite_inferior, l.limite_superior,
                       (b.valor_bruto < l.limite_inferior) AS abaixo,
                       (b.valor_bruto > l.limite_superior) AS acima
                  FROM lim AS l LEFT JOIN base AS b ON TRUE
            ),
            tipos AS (
                SELECT tipo_folha,
                       count(*) AS registros,
                       count(*) FILTER (WHERE abaixo OR acima) AS outliers
                  FROM marcado
                 WHERE tipo_folha IS NOT NULL
                 GROUP BY tipo_folha
            ),
            faixas AS (
                SELECT {", ".join(condicoes)} FROM marcado
            )
            SELECT m.n, m.q1, m.q3, m.media, m.desvio,
                   m.limite_inferior, m.limite_superior,
                   count(m.valor_bruto) AS total,
                   count(*) FILTER (WHERE m.abaixo) AS abaixo,
                   count(*) FILTER (WHERE m.acima) AS acima,
                   (
                       SELECT COALESCE(
                           list(struct_pack(
                               tipo_folha := tipo_folha,
                               registros := registros,
                               outliers := outliers
                           ) ORDER BY registros DESC, tipo_folha),
                           []
                       )
                         FROM tipos
                   ) AS por_tipo,
                   {", ".join(
                       f"f.r{indice}, f.o{indice}"
                       for indice in range(len(FAIXAS_ANOMALIA_VALOR))
                   )}
              FROM marcado AS m CROSS JOIN faixas AS f
             GROUP BY m.n, m.q1, m.q3, m.media, m.desvio,
                      m.limite_inferior, m.limite_superior,
                      {", ".join(
                          f"f.r{indice}, f.o{indice}"
                          for indice in range(len(FAIXAS_ANOMALIA_VALOR))
                      )}
        """
        parametros = [
            conjunto_id,
            conjunto_versao,
            int(competencia),
            *parametros_limiar,
            *parametros_faixas,
        ]
        linha = self.session.query(sql, parametros)[0]
        n = int(linha[0])
        q1, q3, media, desvio = linha[1], linha[2], linha[3], linha[4]
        limite_inferior, limite_superior = linha[5], linha[6]
        total = int(linha[7])
        abaixo = int(linha[8])
        acima = int(linha[9])
        outliers = abaixo + acima
        indice_tipos = 10

        referencia = AnomaliaReferencia(
            n=n,
            limite_inferior=_money(limite_inferior),
            limite_superior=_money(limite_superior),
            q1=_money(q1) if metodo == "iqr" else None,
            q3=_money(q3) if metodo == "iqr" else None,
            iqr=(
                _money(Decimal(str(q3)) - Decimal(str(q1)))
                if metodo == "iqr" and q1 is not None and q3 is not None
                else None
            ),
            media=_money(media) if metodo == "zscore" else None,
            desvio_padrao=_money(desvio) if metodo == "zscore" else None,
        )
        por_tipo = [
            AnomaliaPorTipo(
                tipo_folha=str(item["tipo_folha"]),
                registros=int(item["registros"]),
                outliers=int(item["outliers"]),
            )
            for item in (linha[indice_tipos] or [])
        ]
        faixas_valor: list[AnomaliaFaixaValor] = []
        for indice, (rotulo, _minimo, _maximo) in enumerate(FAIXAS_ANOMALIA_VALOR):
            faixas_valor.append(
                AnomaliaFaixaValor(
                    rotulo=rotulo,
                    registros=int(linha[indice_tipos + 1 + indice * 2]),
                    outliers=int(linha[indice_tipos + 2 + indice * 2]),
                )
            )

        avisos: list[str] = []
        if total == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")
        elif metodo == "zscore" and desvio is not None and Decimal(str(desvio)) == 0:
            avisos.append("desvio_padrao_zero_sem_outliers")
        elif outliers == 0:
            avisos.append(f"sem_outliers_no_metodo:{metodo}")

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "metodo": metodo,
                "limiar": float(limiar),
                "faixas_valor": [rotulo for rotulo, _min, _max in FAIXAS_ANOMALIA_VALOR],
            },
            [
                "outlier estatístico não é irregularidade nem conclusão (AGENTS.md §4).",
                (
                    "a unidade é registro de pagamento, não pessoa; múltiplos vínculos e "
                    "duplicidades preservadas podem inflar contagens (D025/D027)."
                ),
                (
                    "IQR usa quartis por interpolação linear com k configurável; z-score "
                    "usa média e desvio-padrão populacional; ambos sobre valor_bruto da "
                    "competência e do conjunto declarado."
                ),
                (
                    "as duas caudas são contadas: valores muito baixos também podem ser "
                    "sinalizados; confira outliers_inferiores e outliers_superiores."
                ),
                "faixas_valor são faixas analíticas fixas, não o critério de outlier.",
            ],
        )
        return AnomaliasResponse(
            metodo=metodo,  # type: ignore[arg-type]
            limiar=float(limiar),
            referencia=referencia,
            total_registros=total,
            outliers=outliers,
            outliers_inferiores=abaixo,
            outliers_superiores=acima,
            taxa=_pct(outliers, total),
            por_tipo=por_tipo,
            faixas_valor=faixas_valor,
            envelope=envelope,
            avisos=avisos,
        )

    # -------------------------------------------- 10) anomalias detalhadas (D023)
    @_resiliente
    def anomalias_registros(
        self,
        competencia: str,
        conjunto: str | None,
        metodo: str,
        limiar: float | None,
        limite: int,
    ) -> AnomaliasRegistrosResponse:
        """Registros marcados por IQR/z-score — **porta detalhada** (D023)."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if metodo not in LIMIAR_PADRAO:
            raise ParametroInvalido(f"método desconhecido: {metodo!r}.", campo="metodo")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        corte = self._parse_limiar(metodo, limiar)
        chave = (
            "anomalias-registros",
            competencia,
            conjunto_id,
            conjunto_versao,
            metodo,
            corte,
            limite,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_anomalias_registros(
                competencia, conjunto_id, conjunto_versao, metodo, corte, limite
            ),
        )

    def _calcular_anomalias_registros(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        metodo: str,
        limiar: Decimal,
        limite: int,
    ) -> AnomaliasRegistrosResponse:
        if metodo == "iqr":
            limites_sql = (
                "q1 - ? * (q3 - q1) AS limite_inferior, "
                "q3 + ? * (q3 - q1) AS limite_superior"
            )
        else:
            limites_sql = (
                "media - ? * desvio AS limite_inferior, "
                "media + ? * desvio AS limite_superior"
            )
        sql = f"""
            WITH base AS (
                SELECT nome, matricula, sigla_ua, tipo_folha, valor_bruto,
                       registros_na_chave, source_line
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
            ),
            stats AS (
                SELECT quantile_cont(valor_bruto, 0.25) AS q1,
                       quantile_cont(valor_bruto, 0.75) AS q3,
                       avg(valor_bruto) AS media,
                       stddev_pop(valor_bruto) AS desvio
                  FROM base
            ),
            lim AS (
                SELECT {limites_sql} FROM stats
            ),
            marcado AS (
                SELECT b.nome, b.matricula, b.sigla_ua, b.tipo_folha, b.valor_bruto,
                       b.registros_na_chave, b.source_line,
                       l.limite_inferior, l.limite_superior,
                       (b.valor_bruto < l.limite_inferior) AS abaixo,
                       (b.valor_bruto > l.limite_superior) AS acima
                  FROM base AS b CROSS JOIN lim AS l
                 WHERE b.valor_bruto < l.limite_inferior
                    OR b.valor_bruto > l.limite_superior
            )
            SELECT nome, matricula, sigla_ua, tipo_folha, valor_bruto,
                   registros_na_chave,
                   CASE WHEN acima THEN ? ELSE ? END AS criterio,
                   CASE WHEN acima THEN limite_superior ELSE limite_inferior END
                       AS limite_aplicado,
                   CASE WHEN acima THEN valor_bruto - limite_superior
                        ELSE limite_inferior - valor_bruto END AS desvio,
                   count(*) OVER () AS total_outliers
              FROM marcado
             ORDER BY desvio DESC, valor_bruto DESC, source_line
             LIMIT ?
        """
        parametros = [
            conjunto_id,
            conjunto_versao,
            int(competencia),
            limiar,
            limiar,
            f"{metodo}_acima",
            f"{metodo}_abaixo",
            limite,
        ]
        linhas = self.session.query(sql, parametros)
        total_outliers = int(linhas[0][9]) if linhas else 0
        itens = [
            AnomaliaRegistroItem(
                posicao=posicao,
                nome=str(linha[0]),
                matricula=str(linha[1]),
                sigla_ua=str(linha[2]),
                tipo_folha=str(linha[3]),
                valor_bruto=_money(linha[4]) or "0",
                registros_na_chave=int(linha[5]),
                criterio=str(linha[6]),  # type: ignore[arg-type]
                limite_aplicado=_money(linha[7]) or "0",
                desvio=_money(linha[8]) or "0",
            )
            for posicao, linha in enumerate(linhas, start=1)
        ]

        avisos: list[str] = []
        if total_outliers == 0:
            avisos.append(f"sem_outliers_no_metodo:{metodo}")

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "metodo": metodo,
                "limiar": float(limiar),
                "limite": limite,
            },
            [
                (
                    "PORTA DETALHADA (D023): expõe nome, matrícula e valores individuais. "
                    "Uso apenas local; não deve ser consumida pelo Rio Copilot nem por "
                    "exportações agregadas."
                ),
                (
                    "um item é um registro de pagamento; a mesma matrícula pode aparecer "
                    "em mais de uma posição (multiplicidade de chave preservada, D027)."
                ),
                (
                    "posição é a ordem por distância além do limite e valor bruto entre os "
                    "outliers; não é ranking de pessoas."
                ),
                "outlier estatístico não é irregularidade (AGENTS.md §4).",
                (
                    "as duas caudas são consideradas; 'criterio' informa se o limite "
                    "aplicado é o superior (acima) ou o inferior (abaixo)."
                ),
            ],
        )
        return AnomaliasRegistrosResponse(
            metodo=metodo,  # type: ignore[arg-type]
            limiar=float(limiar),
            total_outliers=total_outliers,
            retornados=len(itens),
            itens=itens,
            envelope=envelope,
            avisos=avisos,
        )

    # ---------------------------------------------------------- 11) teto (agregada)
    @_resiliente
    def teto(self, competencia: str, conjunto: str | None) -> TetoResponse:
        """Classificação indicativa em relação ao subsídio do Prefeito."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        chave = ("teto", competencia, conjunto_id, conjunto_versao)
        return self._cache.get_or_set(
            chave, lambda: self._calcular_teto(competencia, conjunto_id, conjunto_versao)
        )

    def _calcular_teto(
        self, competencia: str, conjunto_id: str, conjunto_versao: int
    ) -> TetoResponse:
        vigente = teto_para(competencia)
        teto_valor = vigente.valor
        sql = """
            WITH base AS (
                SELECT tipo_folha, valor_bruto, COALESCE(desc_teto, 0) AS desc_teto
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
            ),
            resumo AS (
                SELECT count(*) AS total,
                       count(*) FILTER (WHERE valor_bruto > ?) AS acima,
                       count(*) FILTER (WHERE desc_teto > 0) AS com_desconto,
                       count(*) FILTER (WHERE valor_bruto > ? AND desc_teto > 0) AS ambos,
                       count(*) FILTER (WHERE valor_bruto <= ? AND desc_teto <= 0) AS dentro
                  FROM base
            ),
            tipos AS (
                SELECT tipo_folha,
                       count(*) AS registros,
                       count(*) FILTER (WHERE valor_bruto > ?) AS acima,
                       count(*) FILTER (WHERE desc_teto > 0) AS com_desconto,
                       count(*) FILTER (WHERE valor_bruto <= ? AND desc_teto <= 0) AS dentro
                  FROM base
                 GROUP BY tipo_folha
            )
            SELECT r.total, r.acima, r.com_desconto, r.ambos, r.dentro,
                   (
                       SELECT COALESCE(
                           list(struct_pack(
                               tipo_folha := tipo_folha,
                               registros := registros,
                               acima_do_teto := acima,
                               com_desconto_excedente_teto := com_desconto,
                               dentro := dentro
                           ) ORDER BY registros DESC, tipo_folha),
                           []
                       )
                         FROM tipos
                   ) AS por_tipo
              FROM resumo AS r
        """
        parametros = [
            conjunto_id,
            conjunto_versao,
            int(competencia),
            teto_valor,
            teto_valor,
            teto_valor,
            teto_valor,
            teto_valor,
        ]
        linha = self.session.query(sql, parametros)[0]
        total = int(linha[0])
        acima = int(linha[1])
        com_desconto = int(linha[2])
        ambos = int(linha[3])
        dentro = int(linha[4])
        por_tipo = [
            TetoPorTipo(
                tipo_folha=str(item["tipo_folha"]),
                registros=int(item["registros"]),
                acima_do_teto=int(item["acima_do_teto"]),
                com_desconto_excedente_teto=int(item["com_desconto_excedente_teto"]),
                dentro=int(item["dentro"]),
            )
            for item in (linha[5] or [])
        ]

        avisos: list[str] = []
        if total == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")
        if vigente.valor_presumido:
            avisos.append("teto_presumido:sem_norma_localizada_para_2026")

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "teto_tabela": "teto_municipal",
                "teto_versao": 1,
                "teto_valor": _money(teto_valor),
                "teto_referencia": vigente.referencia.isoformat(),
                "base_utilizada": "valor_bruto",
            },
            [
                (
                    "o teto é o subsídio do Prefeito (CF art. 37, XI, redação da EC "
                    "41/2003), aplicado por tabela de vigência e pelo valor do último dia "
                    "da competência; meses com mudança de norma são ambíguos por grão da fonte."
                ),
                (
                    "NÃO se sabe quais parcelas a fonte considerou no teto: a fonte publica "
                    "apenas bruto e descontos. A classificação é indicativa e NUNCA uma "
                    "conclusão jurídica (§9.9)."
                ),
                (
                    "a base utilizada é valor_bruto; o teto constitucional pode incidir "
                    "sobre um subconjunto de parcelas que o arquivo não discrimina."
                ),
                (
                    "desc_teto > 0 ('DESCONTOS EXCEDENTE DE TETO') é um sinal da própria "
                    "fonte, não o teto e não prova de extrapolação."
                ),
                (
                    "as categorias acima_do_teto e com_desconto_excedente_teto podem se "
                    "sobrepor; 'dentro' é o resto (nem acima, nem com desconto excedente)."
                ),
                (
                    "valor de 2026 é presumido: não foi localizada norma nova; confiança "
                    "média (REFERENCIAS_EXTERNAS §2)."
                ),
            ],
        )
        return TetoResponse(
            competencia=competencia,
            teto=TetoInfo(
                valor=_money(teto_valor) or "0",
                vigencia_inicio=vigente.vigencia_inicio.isoformat(),
                vigencia_fim=(
                    vigente.vigencia_fim.isoformat() if vigente.vigencia_fim else None
                ),
                norma=vigente.norma,
                confianca=vigente.confianca,
                valor_presumido=vigente.valor_presumido,
            ),
            base_utilizada="valor_bruto",
            classificacao=TetoClassificacao(
                total=total,
                acima_do_teto=acima,
                com_desconto_excedente_teto=com_desconto,
                acima_e_com_desconto=ambos,
                dentro=dentro,
            ),
            por_tipo=por_tipo,
            envelope=envelope,
            avisos=avisos,
        )

    # ------------------------------------------------------ 12) perfil (D023)
    @_resiliente
    def perfil(
        self, matricula: str, conjunto: str | None, limite_competencias: int
    ) -> PerfilResponse:
        """Histórico individual de uma matrícula — **porta detalhada** (D023)."""
        if _RE_MATRICULA.match(matricula or "") is None:
            raise ParametroInvalido(
                "matrícula deve ser texto de 1 a 32 caracteres "
                "(dígitos, letras, ponto, hífen ou sublinhado); zeros à esquerda são "
                "preservados e não há conversão para inteiro.",
                campo="matricula",
            )
        if not 1 <= limite_competencias <= 70:
            raise ParametroInvalido(
                "limite_competencias deve estar entre 1 e 70.", campo="limite_competencias"
            )
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        chave = ("perfil", matricula, conjunto_id, conjunto_versao, limite_competencias)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_perfil(
                matricula, conjunto_id, conjunto_versao, limite_competencias
            ),
        )

    def _calcular_perfil(
        self,
        matricula: str,
        conjunto_id: str,
        conjunto_versao: int,
        limite_competencias: int,
    ) -> PerfilResponse:
        # Uma única consulta: CTEs materializadas garantem uma varredura da
        # matrícula e uma da competência mais recente (sem N+1).
        sql = """
            WITH alvo AS MATERIALIZED (
                SELECT competencia, tipo_folha, sigla_ua, valor_bruto, valor_liquido,
                       registros_na_chave, source_line
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND matricula = ?
            ),
            competencias_alvo AS MATERIALIZED (
                SELECT DISTINCT competencia FROM alvo ORDER BY competencia DESC LIMIT ?
            ),
            base AS MATERIALIZED (
                SELECT a.* FROM alvo AS a
                  JOIN competencias_alvo AS c ON a.competencia = c.competencia
            ),
            vinculos AS (
                SELECT sigla_ua,
                       min(competencia) AS primeira,
                       max(competencia) AS ultima,
                       count(DISTINCT competencia) AS competencias,
                       list(DISTINCT tipo_folha) AS tipos
                  FROM base
                 GROUP BY sigla_ua
            ),
            serie AS (
                SELECT competencia, tipo_folha, sigla_ua, valor_bruto, valor_liquido,
                       registros_na_chave
                  FROM base
                 ORDER BY competencia, sigla_ua, tipo_folha, source_line
            ),
            resumo AS (
                SELECT count(*) AS registros,
                       count(DISTINCT competencia) AS competencias_presentes,
                       min(competencia) AS primeira,
                       max(competencia) AS ultima,
                       COALESCE(sum(valor_bruto), 0) AS bruto_total,
                       COALESCE(sum(valor_liquido), 0) AS liquido_total,
                       avg(valor_bruto) AS media_bruta,
                       quantile_cont(valor_bruto, 0.5) AS mediana_bruta,
                       max(valor_bruto) AS maximo_bruto
                  FROM base
            ),
            ultima AS (
                SELECT max(competencia) AS competencia FROM base
            ),
            meu AS (
                SELECT max(valor_bruto) AS valor
                  FROM base
                 WHERE competencia = (SELECT competencia FROM ultima)
            ),
            competencia_ultima AS MATERIALIZED (
                SELECT valor_bruto
                  FROM v_folha_conjunto AS p
                 WHERE p.conjunto_id = ? AND p.conjunto_versao = ?
                   AND p.competencia = (SELECT competencia FROM ultima)
            ),
            posicao AS (
                SELECT (SELECT competencia FROM ultima) AS competencia,
                       (SELECT valor FROM meu) AS valor,
                       count(*) FILTER (WHERE valor_bruto > (SELECT valor FROM meu)) + 1
                           AS posicao,
                       count(*) AS total
                  FROM competencia_ultima
            )
            SELECT
                (
                    SELECT COALESCE(
                        list(struct_pack(
                            sigla_ua := sigla_ua,
                            primeira := primeira,
                            ultima := ultima,
                            competencias := competencias,
                            tipos := tipos
                        ) ORDER BY sigla_ua),
                        []
                    )
                      FROM vinculos
                ) AS vinculos,
                (
                    SELECT COALESCE(
                        list(struct_pack(
                            competencia := competencia,
                            tipo_folha := tipo_folha,
                            sigla_ua := sigla_ua,
                            valor_bruto := valor_bruto,
                            valor_liquido := valor_liquido,
                            registros_na_chave := registros_na_chave
                        ) ORDER BY competencia, sigla_ua, tipo_folha),
                        []
                    )
                      FROM serie
                ) AS serie,
                (
                    SELECT struct_pack(
                        registros := registros,
                        competencias_presentes := competencias_presentes,
                        primeira := primeira,
                        ultima := ultima,
                        bruto_total := bruto_total,
                        liquido_total := liquido_total,
                        media_bruta := media_bruta,
                        mediana_bruta := mediana_bruta,
                        maximo_bruto := maximo_bruto
                    )
                      FROM resumo
                ) AS resumo,
                (
                    SELECT struct_pack(
                        competencia := competencia,
                        posicao := posicao,
                        total := total,
                        valor := valor
                    )
                      FROM posicao
                ) AS posicao,
                (SELECT count(DISTINCT competencia) FROM alvo) AS competencias_totais
        """
        parametros = [
            conjunto_id,
            conjunto_versao,
            matricula,
            limite_competencias,
            conjunto_id,
            conjunto_versao,
        ]
        linha = self.session.query(sql, parametros)[0]
        vinculos_brutos = linha[0] or []
        serie_bruta = linha[1] or []
        resumo_bruto = linha[2]
        posicao_bruta = linha[3]
        competencias_totais = int(linha[4] or 0)

        if not resumo_bruto or int(resumo_bruto["registros"]) == 0:
            raise RecursoNaoEncontrado(
                "matrícula não encontrada no conjunto e na janela solicitada.",
                campo="matricula",
            )

        vinculos = [
            PerfilVinculo(
                sigla_ua=str(item["sigla_ua"]),
                primeira=_competencia_str(item["primeira"]),
                ultima=_competencia_str(item["ultima"]),
                competencias=int(item["competencias"]),
                tipos=sorted(str(tipo) for tipo in (item["tipos"] or [])),
            )
            for item in vinculos_brutos
        ]
        serie = [
            PerfilSerieItem(
                competencia=_competencia_str(item["competencia"]),
                tipo_folha=str(item["tipo_folha"]),
                sigla_ua=str(item["sigla_ua"]),
                valor_bruto=_money(item["valor_bruto"]) or "0",
                valor_liquido=_money(item["valor_liquido"]) or "0",
                registros_na_chave=int(item["registros_na_chave"]),
            )
            for item in serie_bruta
        ]
        resumo = PerfilResumo(
            registros=int(resumo_bruto["registros"]),
            competencias_presentes=int(resumo_bruto["competencias_presentes"]),
            primeira=_competencia_str(resumo_bruto["primeira"]),
            ultima=_competencia_str(resumo_bruto["ultima"]),
            bruto_total=_money(resumo_bruto["bruto_total"]) or "0",
            liquido_total=_money(resumo_bruto["liquido_total"]) or "0",
            media_bruta=_money(resumo_bruto["media_bruta"]) or "0",
            mediana_bruta=_money(resumo_bruto["mediana_bruta"]),
            maximo_bruto=_money(resumo_bruto["maximo_bruto"]) or "0",
        )
        if not posicao_bruta or posicao_bruta.get("competencia") is None:
            raise RecursoNaoEncontrado(
                "matrícula sem competência observável para posição.", campo="matricula"
            )
        posicao = PerfilPosicao(
            competencia=_competencia_str(posicao_bruta["competencia"]),
            posicao=int(posicao_bruta["posicao"]),
            total=int(posicao_bruta["total"]),
            valor=_money(posicao_bruta["valor"]) or "0",
        )

        competencias = sorted({item.competencia for item in serie})
        avisos: list[str] = []
        if len(vinculos) > 1:
            avisos.append(f"multiplos_vinculos:{len(vinculos)}")
        chaves_multiplas = sum(1 for item in serie if item.registros_na_chave > 1)
        if chaves_multiplas:
            avisos.append(f"registros_em_chave_multipla:{chaves_multiplas}")
        negativos = sum(1 for item in serie if Decimal(item.valor_liquido) < 0)
        if negativos:
            avisos.append(f"liquido_negativo:{negativos}")
        if competencias_totais > limite_competencias:
            avisos.append(f"historico_limitado:{limite_competencias}")

        envelope = self._envelope(
            competencias,
            (conjunto_id, conjunto_versao),
            {
                "matricula": matricula,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "limite_competencias": limite_competencias,
                "janela": "ultimas_competencias_em_que_a_matricula_aparece",
            },
            [
                (
                    "PORTA DETALHADA (D023): expõe matrícula, valores individuais e histórico. "
                    "Uso apenas local; não deve ser consumida pelo Rio Copilot nem por "
                    "exportações agregadas."
                ),
                (
                    "a matrícula é texto exato: zeros à esquerda são preservados e não há "
                    "conversão para inteiro (D044)."
                ),
                (
                    "vínculos são agrupamentos observados por sigla_ua; a mesma pessoa pode "
                    "ter múltiplos vínculos e eles NÃO são consolidados (D025)."
                ),
                (
                    "cada item da série é um registro de pagamento; registros_na_chave > 1 "
                    "indica multiplicidade de chave preservada (D027)."
                ),
                (
                    "posição é por registro de valor bruto na última competência observada, "
                    "não por pessoa; empates compartilham a posição."
                ),
                (
                    "a janela usa as N competências mais recentes em que a matrícula "
                    "aparece; ausência de registro não é desligamento confirmado (§9.11)."
                ),
                (
                    "bruto e líquido são valores oficiais independentes; a soma dos "
                    "descontos não reproduz o líquido (D034)."
                ),
            ],
        )
        return PerfilResponse(
            matricula=matricula,
            vinculos=vinculos,
            serie=serie,
            resumo=resumo,
            posicao=posicao,
            envelope=envelope,
            avisos=avisos,
        )


__all__ = [
    "CACHE_TTL_SECONDS",
    "CONJUNTO_PADRAO",
    "FAIXAS_ANOMALIA_VALOR",
    "FAIXAS_PADRAO",
    "FAIXAS_SUPERSALARIO_PADRAO",
    "LIMIAR_PADRAO",
    "METRICAS_EVOLUCAO",
    "METRICAS_SERIE",
    "AnalyticsService",
]
