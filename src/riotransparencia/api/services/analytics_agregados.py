"""Agregados: resumo, série, distribuição, ranking, concentração, composição e evolução."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from riotransparencia.api.errors import (
    ParametroInvalido,
)
from riotransparencia.api.schemas import (
    ComposicaoResponse,
    ComposicaoTipo,
    ConcentracaoRegistrosResponse,
    ConcentracaoResponse,
    DistribuicaoResponse,
    EvolucaoTipoResponse,
    EvolucaoTipoSerie,
    FaixaDistribuicao,
    LorenzPonto,
    PercentisDistribuicao,
    RankingItem,
    RankingResponse,
    RegistroDetalhadoItem,
    ResumoResponse,
    SeriePonto,
    SerieResponse,
)
from riotransparencia.api.services.analytics_common import (
    _ORDEM_RANKING,
    _RE_FAIXA_ABERTA,
    _RE_FAIXA_FECHADA,
    FAIXAS_PADRAO,
    MAX_FAIXAS,
    METRICAS_EVOLUCAO,
    METRICAS_SERIE,
    _competencia_str,
    _condicao_area,
    _money,
    _pct,
    _resiliente,
)

#: Recortes da concentração por registro: (quantil, percentil exibido).
_RECORTES_CONCENTRACAO: dict[str, tuple[float, int]] = {
    "top1": (0.99, 99),
    "top5": (0.95, 95),
    "top10": (0.90, 90),
}


class AnalyticsAgregadosMixin:
    """Agregados: resumo, série, distribuição, ranking, concentração, composição e evolução."""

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
        precos: str = "nominal",
        referencia: str | None = None,
    ) -> SerieResponse:
        """Série por competência para uma métrica e um conjunto."""
        if metrica not in METRICAS_SERIE:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        de, ate = self._validar_periodo(de, ate)
        area = self._validar_area(area)
        precos = self._validar_precos(precos)
        referencia = self._validar_referencia(referencia)
        chave = (
            "serie",
            conjunto_id,
            conjunto_versao,
            metrica,
            de,
            ate,
            area,
            precos,
            referencia,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_serie(
                conjunto_id,
                conjunto_versao,
                metrica,
                de,
                ate,
                area,
                precos,
                referencia,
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
        precos: str = "nominal",
        referencia: str | None = None,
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
        correcao, avisos_correcao = self._correcao_info(
            precos, referencia, competencias, monetaria=monetaria, referencia_padrao=ate
        )
        avisos = self._avisos_area(area) + avisos_correcao
        if correcao.tipo == "real":
            pontos = self._corrigir_pontos(pontos, correcao)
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
                "precos": correcao.tipo,
                "referencia": correcao.referencia,
                **self._filtros_mapeamento(area),
            },
            [
                (
                    "meses sem publicação não aparecem na série; nenhum valor é "
                    "interpolado ou imputado."
                ),
                "multiplicidade de chave de negócio é preservada; não há consolidação (D027).",
                "a comparação entre competências só é válida dentro do mesmo conjunto (D026).",
                (
                    "valores nominais são o padrão; quando a correção pelo IPCA está "
                    "ativa, o bloco correcao informa série, referência, fonte e data."
                ),
                (
                    "a correção monetária é leitura deflacionada do mesmo valor oficial; "
                    "ela não altera o dado publicado nem o líquido oficial (D034)."
                ),
            ],
        )
        return SerieResponse(
            metrica=metrica,
            pontos=pontos,
            correcao=correcao,
            envelope=envelope,
            avisos=avisos,
        )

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
        offset: int = 0,
    ) -> RankingResponse:
        """Porta detalhada (D023): registros individuais, uso apenas local."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if ordem not in _ORDEM_RANKING:
            raise ParametroInvalido(f"ordem desconhecida: {ordem!r}.", campo="ordem")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        if offset < 0:
            raise ParametroInvalido("offset deve ser maior ou igual a 0.", campo="offset")
        area = self._validar_area(area)
        chave = (
            "ranking",
            competencia,
            conjunto_id,
            conjunto_versao,
            limite,
            offset,
            ordem,
            area,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_ranking(
                competencia, conjunto_id, conjunto_versao, limite, ordem, area, offset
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
        offset: int = 0,
    ) -> RankingResponse:
        ordenacao = _ORDEM_RANKING[ordem]
        filtro_area = _condicao_area(area)
        base_where = (
            f"WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?{filtro_area}"
        )
        total = int(
            self.session.query(
                f"SELECT count(*) FROM v_folha_conjunto {base_where}",
                [conjunto_id, conjunto_versao, int(competencia)],
            )[0][0]
        )
        sql = f"""
            SELECT nome, matricula, sigla_ua, tipo_folha,
                   valor_bruto, valor_liquido, registros_na_chave
              FROM v_folha_conjunto
             {base_where}
             ORDER BY {ordenacao}, source_line
             LIMIT ? OFFSET ?
        """
        linhas = self.session.query(
            sql,
            [conjunto_id, conjunto_versao, int(competencia), int(limite), int(offset)],
        )
        itens = [
            RankingItem(
                posicao=offset + posicao,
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
                "offset": offset,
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
                    "posição é a ordenação escolhida dentro da competência e do "
                    "conjunto; não é ranking de pessoas. Empates são desempatados por "
                    "source_line."
                ),
            ],
        )
        return RankingResponse(
            itens=itens,
            total=total,
            offset=offset,
            limite=limite,
            envelope=envelope,
            avisos=self._avisos_area(area),
        )

    # -------------------------------------------------------- 5) concentração
    @_resiliente
    def concentracao(
        self,
        competencia: str,
        conjunto: str | None,
        area: str | None = None,
    ) -> ConcentracaoResponse:
        """Participação populacional, maiores registros, Gini e Lorenz (grão: registro)."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        area = self._validar_area(area)
        chave = ("concentracao", competencia, conjunto_id, conjunto_versao, area)
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_concentracao(
                competencia, conjunto_id, conjunto_versao, area
            ),
        )

    def _calcular_concentracao(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        area: str | None = None,
    ) -> ConcentracaoResponse:
        parametros = [conjunto_id, conjunto_versao, int(competencia)]
        filtro_area = _condicao_area(area)
        # Uma única leitura/ordenação serve percentis, as duas famílias de top N,
        # o Gini e a curva de Lorenz. Nenhuma consulta por faixa (sem N+1).
        sql = f"""
            WITH base AS (
                SELECT valor_bruto, matricula, sigla_ua, tipo_folha, source_line
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?{filtro_area}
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
        avisos.extend(self._avisos_area(area))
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
                **self._filtros_mapeamento(area),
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

    # ----------------------------------------- 5b) concentração detalhada (D023)
    @_resiliente
    def concentracao_registros(
        self,
        competencia: str,
        conjunto: str | None,
        recorte: str,
        limite: int = 50,
        offset: int = 0,
        ordem: str = "bruto",
        area: str | None = None,
    ) -> ConcentracaoRegistrosResponse:
        """**Porta detalhada (D023):** registros que compõem o top 1%/5%/10%."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if recorte not in _RECORTES_CONCENTRACAO:
            raise ParametroInvalido(
                f"recorte desconhecido: {recorte!r}. Use top1, top5 ou top10.",
                campo="recorte",
            )
        if ordem not in _ORDEM_RANKING:
            raise ParametroInvalido(f"ordem desconhecida: {ordem!r}.", campo="ordem")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        if offset < 0:
            raise ParametroInvalido("offset deve ser maior ou igual a 0.", campo="offset")
        area = self._validar_area(area)
        chave = (
            "concentracao-registros",
            competencia,
            conjunto_id,
            conjunto_versao,
            recorte,
            limite,
            offset,
            ordem,
            area,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_concentracao_registros(
                competencia,
                conjunto_id,
                conjunto_versao,
                recorte,
                limite,
                offset,
                ordem,
                area,
            ),
        )

    def _calcular_concentracao_registros(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        recorte: str,
        limite: int,
        offset: int,
        ordem: str,
        area: str | None = None,
    ) -> ConcentracaoRegistrosResponse:
        quantil, percentil = _RECORTES_CONCENTRACAO[recorte]
        filtro_area = _condicao_area(area)
        sql_stats = f"""
            WITH base AS MATERIALIZED (
                SELECT valor_bruto
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?{filtro_area}
            ),
            stats AS (
                SELECT count(*) AS n,
                       quantile_cont(valor_bruto, ?) AS limiar
                  FROM base
            )
            SELECT s.n,
                   s.limiar,
                   CASE
                       WHEN s.limiar IS NULL THEN 0
                       ELSE (SELECT count(*) FROM base WHERE valor_bruto >= s.limiar)
                   END AS total
              FROM stats AS s
        """
        linha = self.session.query(
            sql_stats,
            [conjunto_id, conjunto_versao, int(competencia), float(quantil)],
        )[0]
        n_base = int(linha[0])
        limiar = linha[1]
        total = int(linha[2])

        itens: list[RegistroDetalhadoItem] = []
        if total > 0 and limiar is not None:
            sql = f"""
                SELECT nome, matricula, sigla_ua, tipo_folha,
                       valor_bruto, valor_liquido, registros_na_chave
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
                   {filtro_area}
                   AND valor_bruto >= ?
                 ORDER BY {_ORDEM_RANKING[ordem]}, source_line
                 LIMIT ? OFFSET ?
            """
            linhas = self.session.query(
                sql,
                [
                    conjunto_id,
                    conjunto_versao,
                    int(competencia),
                    limiar,
                    int(limite),
                    int(offset),
                ],
            )
            itens = [
                RegistroDetalhadoItem(
                    posicao=offset + posicao,
                    nome=str(item[0]),
                    matricula=str(item[1]),
                    sigla_ua=str(item[2]),
                    tipo_folha=str(item[3]),
                    valor_bruto=_money(item[4]) or "0",
                    valor_liquido=_money(item[5]) or "0",
                    registros_na_chave=int(item[6]),
                )
                for posicao, item in enumerate(linhas, start=1)
            ]

        avisos: list[str] = []
        if total == 0:
            avisos.append(f"sem_registros_no_recorte:{recorte}")
        avisos.extend(self._avisos_area(area))

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "recorte": recorte,
                "percentil": percentil,
                "limiar": _money(limiar) if limiar is not None else None,
                "offset": offset,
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
                    "o recorte reutiliza o mesmo limiar do agregado (quantile_cont "
                    "p99/p95/p90) e inclui todos os registros com valor_bruto >= limiar: "
                    "empates no limiar entram inteiros."
                ),
                (
                    "um item é um registro de pagamento, não uma pessoa; a mesma "
                    "matrícula pode aparecer mais de uma vez (multiplicidade preservada, D027)."
                ),
                (
                    "a posição segue a ordenação escolhida na competência; não é um "
                    "ranking de pessoas."
                ),
                "concentração de registros não implica irregularidade (AGENTS.md §4).",
            ],
        )
        return ConcentracaoRegistrosResponse(
            competencia=competencia,
            recorte=recorte,  # type: ignore[arg-type]
            percentil=percentil,
            limiar=_money(limiar) if limiar is not None else None,
            total=total,
            n_registros_base=n_base,
            offset=offset,
            limite=limite,
            itens=itens,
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
    def evolucao_tipo(
        self,
        de: str,
        ate: str,
        tipos: str,
        metrica: str,
        precos: str = "nominal",
        referencia: str | None = None,
    ) -> EvolucaoTipoResponse:
        """Série de até cinco tipos de folha no período."""
        de, ate = self._validar_periodo(de, ate)
        if metrica not in METRICAS_EVOLUCAO:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        lista = self._parse_tipos(tipos)
        precos = self._validar_precos(precos)
        referencia = self._validar_referencia(referencia)
        chave = (
            "evolucao-tipo",
            de,
            ate,
            tuple(lista),
            metrica,
            precos,
            referencia,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_evolucao(
                de, ate, lista, metrica, precos, referencia
            ),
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
        self,
        de: str,
        ate: str,
        tipos: list[str],
        metrica: str,
        precos: str = "nominal",
        referencia: str | None = None,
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
        competencias = sorted({ponto.competencia for serie in por_tipo.values() for ponto in serie})
        correcao, avisos_correcao = self._correcao_info(
            precos, referencia, competencias, monetaria=monetaria, referencia_padrao=ate
        )
        series = []
        for tipo in tipos:
            pontos = por_tipo.get(tipo, [])
            if correcao.tipo == "real":
                pontos = self._corrigir_pontos(pontos, correcao)
            series.append(EvolucaoTipoSerie(tipo_folha=tipo, pontos=pontos))
        avisos = avisos_correcao + [
            f"tipo_sem_dados:{tipo}" for tipo in tipos if not por_tipo.get(tipo)
        ]
        envelope = self._envelope(
            competencias,
            None,
            {
                "de": de,
                "ate": ate,
                "tipos": tipos,
                "metrica": metrica,
                "precos": correcao.tipo,
                "referencia": correcao.referencia,
            },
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
                (
                    "a correção pelo IPCA é opcional; o bloco correcao informa se os "
                    "valores são nominais ou reais e qual referência foi usada."
                ),
            ],
        )
        return EvolucaoTipoResponse(
            series=series, correcao=correcao, envelope=envelope, avisos=avisos
        )


__all__ = ["AnalyticsAgregadosMixin"]
