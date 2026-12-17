"""Constantes, helpers e cache do serviço analítico (extraídos na Fase 10).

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
import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, TypeVar

from riotransparencia.analytics import mapeamento as mapeamento_mod
from riotransparencia.analytics.mapeamento import (
    AREAS,
    MAPEAMENTO_VERSION,
    PREFIXOS,
    Orgao,
    mapear,
)

T = TypeVar("T")

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 30.0
CONJUNTO_PADRAO = "folha_mensal"
FAIXAS_PADRAO = "0-5000,5000-10000,10000-20000,20000-50000,50000+"
MAX_FAIXAS = 20

#: Comparação contextual (spec §13): grupos fechados, nunca SQL livre.
GRUPOS_COMPARACAO = ("orgao", "area", "geral")
METRICAS_COMPARACAO: dict[str, str] = {
    "bruto": "valor_bruto",
    "liquido": "valor_liquido",
}
K_MINIMO_PADRAO = 5
K_MINIMO_MAXIMO = 100

#: Linha do tempo (spec §9.11): limiar percentual absoluto configurável.
LIMIAR_VARIACAO_PADRAO = Decimal(30)
LIMIAR_VARIACAO_MAXIMO = Decimal(1000)

#: Correção monetária (spec §7.1): nominal é o padrão e nunca depende de rede.
PRECOS = ("nominal", "real")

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

#: Ordens permitidas nas portas detalhadas. O valor da string vem sempre deste
#: dicionário fechado; nunca há interpolação de texto do usuário no SQL.
_ORDEM_RANKING = {
    "bruto": "valor_bruto DESC",
    "bruto_menor": "valor_bruto ASC",
    "liquido": "valor_liquido DESC",
    "liquido_menor": "valor_liquido ASC",
    "nome": "lower(nome) ASC",
    "nome_desc": "lower(nome) DESC",
    "unidade": "lower(sigla_ua) ASC",
    "unidade_desc": "lower(sigla_ua) DESC",
    "tipo_folha": "lower(tipo_folha) ASC",
    "tipo_folha_desc": "lower(tipo_folha) DESC",
}

_ORDEM_ANOMALIAS = {
    "desvio": "desvio DESC, valor_bruto DESC",
    "desvio_menor": "desvio ASC, valor_bruto ASC",
    "bruto": "valor_bruto DESC",
    "bruto_menor": "valor_bruto ASC",
    "liquido": "valor_liquido DESC",
    "liquido_menor": "valor_liquido ASC",
    "nome": "lower(nome) ASC",
    "nome_desc": "lower(nome) DESC",
    "unidade": "lower(sigla_ua) ASC",
    "unidade_desc": "lower(sigla_ua) DESC",
    "tipo_folha": "lower(tipo_folha) ASC",
    "tipo_folha_desc": "lower(tipo_folha) DESC",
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
    """Cache em memória com expiração e limite de entradas.

    Entradas expiradas são removidas a cada inserção e o total é limitado
    (padrão 256). Isso evita retenção indefinida de chaves de rotas detalhadas
    (matrícula) além do TTL declarado.
    """

    def __init__(self, ttl_seconds: float, max_entries: int = 256) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max(1, int(max_entries))
        self._entries: dict[tuple[Any, ...], tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def _purgar_expirados(self, agora: float) -> None:
        expirados = [chave for chave, (expira, _) in self._entries.items() if expira <= agora]
        for chave in expirados:
            self._entries.pop(chave, None)

    def get_or_set(self, key: tuple[Any, ...], factory: Callable[[], T]) -> T:
        agora = time.monotonic()
        with self._lock:
            self._purgar_expirados(agora)
            entrada = self._entries.get(key)
            if entrada is not None and entrada[0] > agora:
                return entrada[1]
        # Cálculo fora do lock para não serializar consultas distintas.
        valor = factory()
        with self._lock:
            agora = time.monotonic()
            self._purgar_expirados(agora)
            if len(self._entries) >= self._max_entries:
                mais_antiga = min(self._entries, key=lambda chave: self._entries[chave][0])
                self._entries.pop(mais_antiga, None)
            self._entries[key] = (agora + self._ttl, valor)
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
    if isinstance(value, float):
        return format(
            Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
            "f",
        )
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

