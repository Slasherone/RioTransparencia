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

import json
import re
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, TypeVar

from riotransparencia.api.errors import ParametroInvalido, RecursoNaoEncontrado
from riotransparencia.api.schemas import (
    ComposicaoResponse,
    ComposicaoTipo,
    ConcentracaoResponse,
    DistribuicaoResponse,
    Envelope,
    EnvelopeConjunto,
    EvolucaoTipoResponse,
    EvolucaoTipoSerie,
    FaixaDistribuicao,
    LorenzPonto,
    PercentisDistribuicao,
    RankingItem,
    RankingResponse,
    ResumoResponse,
    SeriePonto,
    SerieResponse,
)
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import AnalyticsSession, open_session

T = TypeVar("T")

CACHE_TTL_SECONDS = 30.0
CONJUNTO_PADRAO = "folha_mensal"
FAIXAS_PADRAO = "0-5000,5000-10000,10000-20000,20000-50000,50000+"
MAX_FAIXAS = 20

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
        """Sessão DuckDB preguiçosa: criar a app não abre o banco analítico."""
        if self._session is None:
            with self._session_lock:
                if self._session is None:
                    self._session = open_session(self._settings)
        return self._session

    def _competencias_existentes(self) -> set[str]:
        def carregar() -> set[str]:
            linhas = self.session.query("SELECT DISTINCT competencia FROM v_pagamento ORDER BY 1")
            return {_competencia_str(linha[0]) for linha in linhas}

        return self._cache.get_or_set(("meta", "competencias"), carregar)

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

    def _etl_run_ids(self, competencias: list[str]) -> list[str]:
        if not competencias:
            return []
        valores = [int(c) for c in competencias]
        marcadores = ", ".join("?" for _ in valores)
        linhas = self.session.query(
            f"SELECT DISTINCT etl_run_id FROM v_pagamento "
            f"WHERE competencia IN ({marcadores}) ORDER BY etl_run_id",
            valores,
        )
        return [str(linha[0]) for linha in linhas if linha[0] is not None]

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
    def resumo(self, competencia: str, conjunto: str | None) -> ResumoResponse:
        """Agregados de uma competência no conjunto declarado (rota agregada)."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        chave = ("resumo", competencia, conjunto_id, conjunto_versao)
        return self._cache.get_or_set(
            chave, lambda: self._calcular_resumo(competencia, conjunto_id, conjunto_versao)
        )

    def _calcular_resumo(
        self, competencia: str, conjunto_id: str, conjunto_versao: int
    ) -> ResumoResponse:
        sql = """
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
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
        """
        linha = self.session.query(sql, [conjunto_id, conjunto_versao, int(competencia)])[0]
        quantis = list(linha[9] or [None] * 5)
        while len(quantis) < 5:
            quantis.append(None)

        avisos: list[str] = []
        if int(linha[0]) == 0:
            avisos.append(f"conjunto_sem_registros:{conjunto_id}@{conjunto_versao}")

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
    def serie(self, conjunto: str | None, metrica: str, de: str, ate: str) -> SerieResponse:
        """Série por competência para uma métrica e um conjunto."""
        if metrica not in METRICAS_SERIE:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        de, ate = self._validar_periodo(de, ate)
        chave = ("serie", conjunto_id, conjunto_versao, metrica, de, ate)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_serie(conjunto_id, conjunto_versao, metrica, de, ate),
        )

    def _calcular_serie(
        self, conjunto_id: str, conjunto_versao: int, metrica: str, de: str, ate: str
    ) -> SerieResponse:
        expressao, monetaria = METRICAS_SERIE[metrica]
        sql = f"""
            SELECT competencia, {expressao} AS valor
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ?
               AND competencia BETWEEN ? AND ?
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
        avisos = [] if pontos else [f"sem_registros:{conjunto_id}@{conjunto_versao}"]
        envelope = self._envelope(
            competencias,
            (conjunto_id, conjunto_versao),
            {
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "metrica": metrica,
                "de": de,
                "ate": ate,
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
    def ranking(
        self, competencia: str, conjunto: str | None, limite: int, ordem: str
    ) -> RankingResponse:
        """Porta detalhada (D023): registros individuais, uso apenas local."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if ordem not in _ORDEM_RANKING:
            raise ParametroInvalido(f"ordem desconhecida: {ordem!r}.", campo="ordem")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        chave = ("ranking", competencia, conjunto_id, conjunto_versao, limite, ordem)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_ranking(
                competencia, conjunto_id, conjunto_versao, limite, ordem
            ),
        )

    def _calcular_ranking(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        limite: int,
        ordem: str,
    ) -> RankingResponse:
        ordenacao = _ORDEM_RANKING[ordem]
        sql = f"""
            SELECT nome, matricula, sigla_ua, tipo_folha,
                   valor_bruto, valor_liquido, registros_na_chave
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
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
        return RankingResponse(itens=itens, envelope=envelope, avisos=[])

    # -------------------------------------------------------- 5) concentração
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


__all__ = [
    "CACHE_TTL_SECONDS",
    "CONJUNTO_PADRAO",
    "FAIXAS_PADRAO",
    "METRICAS_EVOLUCAO",
    "METRICAS_SERIE",
    "AnalyticsService",
]
