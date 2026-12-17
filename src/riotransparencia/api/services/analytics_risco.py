"""Supersalários, anomalias e teto constitucional."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from riotransparencia.api.errors import (
    ParametroInvalido,
)
from riotransparencia.api.schemas import (
    AnomaliaFaixaValor,
    AnomaliaPorTipo,
    AnomaliaReferencia,
    AnomaliaRegistroItem,
    AnomaliasRegistrosResponse,
    AnomaliasResponse,
    Recorrencia,
    RecorrenciaFaixa,
    RegistroDetalhadoItem,
    SupersalarioFaixa,
    SupersalariosRegistrosResponse,
    SupersalariosResponse,
    SupersalarioTipo,
)
from riotransparencia.api.services.analytics_common import (
    _ORDEM_ANOMALIAS,
    _ORDEM_RANKING,
    _RE_LIMITE,
    FAIXAS_ANOMALIA_VALOR,
    FAIXAS_SUPERSALARIO_PADRAO,
    LIMIAR_PADRAO,
    MAX_LIMIAR,
    MAX_LIMITES_SUPERSALARIO,
    _condicao_area,
    _money,
    _pct,
    _resiliente,
)


class AnalyticsRiscoMixin:
    """Supersalários, anomalias e teto constitucional."""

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

    # --------------------------------- 8b) supersalários detalhados (D023)
    @_resiliente
    def supersalarios_registros(
        self,
        competencia: str,
        conjunto: str | None,
        piso: str,
        area: str | None = None,
        tipo_folha: str | None = None,
        busca: str | None = None,
        ordem: str = "bruto",
        offset: int = 0,
        limite: int = 50,
    ) -> SupersalariosRegistrosResponse:
        """**Porta detalhada (D023):** registros com ``valor_bruto >= piso``.

        A busca livre é recebida no corpo JSON (nunca em query string) e não é
        devolvida em metadados da resposta.
        """
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        valor_piso = self._parse_piso_supersalario(piso)
        area = self._validar_area(area)
        if ordem not in _ORDEM_RANKING:
            raise ParametroInvalido(f"ordem desconhecida: {ordem!r}.", campo="ordem")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        if offset < 0:
            raise ParametroInvalido("offset deve ser maior ou igual a 0.", campo="offset")
        tipo = (tipo_folha or "").strip() or None
        if tipo is not None and len(tipo) > 200:
            raise ParametroInvalido("tipo_folha deve ter no máximo 200 caracteres.", campo="tipo_folha")
        termo = (busca or "").strip() or None
        if termo is not None and len(termo) > 120:
            raise ParametroInvalido("busca deve ter no máximo 120 caracteres.", campo="busca")
        chave = (
            "supersalarios-registros",
            competencia,
            conjunto_id,
            conjunto_versao,
            str(valor_piso),
            area,
            tipo,
            termo,
            ordem,
            offset,
            limite,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_supersalarios_registros(
                competencia,
                conjunto_id,
                conjunto_versao,
                valor_piso,
                area,
                tipo,
                termo,
                ordem,
                offset,
                limite,
            ),
        )

    def _parse_piso_supersalario(self, piso: str) -> Decimal:
        texto = str(piso or "").strip()
        if not texto or _RE_LIMITE.match(texto) is None:
            raise ParametroInvalido(
                "piso inválido: use um valor absoluto como 20000 ou 20000.50.",
                campo="piso",
            )
        valor = Decimal(texto)
        if not valor.is_finite() or valor <= 0 or valor > Decimal(1000000000):
            raise ParametroInvalido(
                f"piso fora do intervalo permitido: {texto!r}.", campo="piso"
            )
        return valor

    def _calcular_supersalarios_registros(
        self,
        competencia: str,
        conjunto_id: str,
        conjunto_versao: int,
        piso: Decimal,
        area: str | None,
        tipo_folha: str | None,
        busca: str | None,
        ordem: str,
        offset: int,
        limite: int,
    ) -> SupersalariosRegistrosResponse:
        filtro_area = _condicao_area(area)
        filtros: list[str] = []
        parametros_base: list[Any] = [conjunto_id, conjunto_versao, int(competencia), piso]
        if tipo_folha:
            filtros.append(" AND tipo_folha = ?")
            parametros_base.append(tipo_folha)
        if busca:
            filtros.append(
                " AND ("
                "contains(lower(COALESCE(nome, '')), lower(?)) "
                "OR contains(COALESCE(matricula, ''), ?) "
                "OR contains(lower(COALESCE(sigla_ua, '')), lower(?))"
                ")"
            )
            parametros_base.extend([busca, busca, busca])
        filtros_sql = "".join(filtros)
        base_cte = f"""
            WITH base AS MATERIALIZED (
                SELECT nome, matricula, sigla_ua, tipo_folha,
                       valor_bruto, valor_liquido, registros_na_chave, source_line
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
                   AND valor_bruto >= ?{filtro_area}{filtros_sql}
            )
        """
        contagem = self.session.query(
            base_cte + " SELECT count(*) AS total, "
            "count(DISTINCT matricula) AS matriculas FROM base",
            parametros_base,
        )[0]
        total = int(contagem[0])
        total_matriculas = int(contagem[1])

        itens: list[RegistroDetalhadoItem] = []
        if total > 0:
            sql = base_cte + f"""
                SELECT nome, matricula, sigla_ua, tipo_folha,
                       valor_bruto, valor_liquido, registros_na_chave
                  FROM base
                 ORDER BY {_ORDEM_RANKING[ordem]}, source_line
                 LIMIT ? OFFSET ?
            """
            linhas = self.session.query(
                sql, [*parametros_base, int(limite), int(offset)]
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

        piso_texto = _money(piso) or "0"
        avisos: list[str] = []
        if total == 0:
            avisos.append(f"sem_registros_acima_do_piso:{piso_texto}")
        avisos.extend(self._avisos_area(area))

        envelope = self._envelope(
            [competencia],
            (conjunto_id, conjunto_versao),
            {
                "competencia": competencia,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "piso": piso_texto,
                "tipo_folha": tipo_folha,
                "busca_aplicada": bool(busca),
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
                    "piso é filtro analítico (valor_bruto >= piso), não limite "
                    "jurídico nem o teto constitucional."
                ),
                (
                    "um item é um registro de pagamento, não uma pessoa; a mesma "
                    "matrícula pode aparecer mais de uma vez (multiplicidade preservada, D027)."
                ),
                (
                    "a busca livre é local e não é devolvida em metadados; quando "
                    "informada, restringe por nome, matrícula ou unidade."
                ),
                "remuneração elevada não é irregularidade (AGENTS.md §4).",
            ],
        )
        return SupersalariosRegistrosResponse(
            competencia=competencia,
            piso=piso_texto,
            total=total,
            total_matriculas_distintas=total_matriculas,
            offset=offset,
            limite=limite,
            itens=itens,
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
        offset: int = 0,
        ordem: str = "desvio",
    ) -> AnomaliasRegistrosResponse:
        """Registros marcados por IQR/z-score — **porta detalhada** (D023)."""
        competencia = self._validar_competencia(competencia)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        if metodo not in LIMIAR_PADRAO:
            raise ParametroInvalido(f"método desconhecido: {metodo!r}.", campo="metodo")
        if not 1 <= limite <= 500:
            raise ParametroInvalido("limite deve estar entre 1 e 500.", campo="limite")
        if offset < 0:
            raise ParametroInvalido("offset deve ser maior ou igual a 0.", campo="offset")
        if ordem not in _ORDEM_ANOMALIAS:
            raise ParametroInvalido(f"ordem desconhecida: {ordem!r}.", campo="ordem")
        corte = self._parse_limiar(metodo, limiar)
        chave = (
            "anomalias-registros",
            competencia,
            conjunto_id,
            conjunto_versao,
            metodo,
            corte,
            limite,
            offset,
            ordem,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_anomalias_registros(
                competencia,
                conjunto_id,
                conjunto_versao,
                metodo,
                corte,
                limite,
                offset,
                ordem,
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
        offset: int = 0,
        ordem: str = "desvio",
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
        cte = f"""
            WITH base AS MATERIALIZED (
                SELECT nome, matricula, sigla_ua, tipo_folha, valor_bruto,
                       valor_liquido, registros_na_chave, source_line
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
                       b.valor_liquido, b.registros_na_chave, b.source_line,
                       l.limite_inferior, l.limite_superior,
                       (b.valor_bruto < l.limite_inferior) AS abaixo,
                       (b.valor_bruto > l.limite_superior) AS acima
                  FROM base AS b CROSS JOIN lim AS l
                 WHERE b.valor_bruto < l.limite_inferior
                    OR b.valor_bruto > l.limite_superior
            )
        """
        total_outliers = int(
            self.session.query(
                cte + " SELECT count(*) FROM marcado",
                [conjunto_id, conjunto_versao, int(competencia), limiar, limiar],
            )[0][0]
        )
        sql = cte + f"""
            SELECT nome, matricula, sigla_ua, tipo_folha, valor_bruto, valor_liquido,
                   registros_na_chave,
                   CASE WHEN acima THEN ? ELSE ? END AS criterio,
                   CASE WHEN acima THEN limite_superior ELSE limite_inferior END
                       AS limite_aplicado,
                   CASE WHEN acima THEN valor_bruto - limite_superior
                        ELSE limite_inferior - valor_bruto END AS desvio
              FROM marcado
             ORDER BY {_ORDEM_ANOMALIAS[ordem]}, source_line
             LIMIT ? OFFSET ?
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
            offset,
        ]
        linhas = self.session.query(sql, parametros)
        itens = [
            AnomaliaRegistroItem(
                posicao=offset + posicao,
                nome=str(linha[0]),
                matricula=str(linha[1]),
                sigla_ua=str(linha[2]),
                tipo_folha=str(linha[3]),
                valor_bruto=_money(linha[4]) or "0",
                valor_liquido=_money(linha[5]) or "0",
                registros_na_chave=int(linha[6]),
                criterio=str(linha[7]),  # type: ignore[arg-type]
                limite_aplicado=_money(linha[8]) or "0",
                desvio=_money(linha[9]) or "0",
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
                "offset": offset,
                "ordem": ordem,
                "total_outliers": total_outliers,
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
                    "posição segue a ordenação escolhida (padrão: distância além do "
                    "limite e valor bruto entre os outliers); não é ranking de pessoas."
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
            offset=offset,
            limite=limite,
            ordem=ordem,
            itens=itens,
            envelope=envelope,
            avisos=avisos,
        )


__all__ = ["AnalyticsRiscoMixin"]
