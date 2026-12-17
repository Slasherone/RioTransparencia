"""Comparação contextual, linha do tempo e perfil individual."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from riotransparencia.analytics.mapeamento import (
    mapear,
)
from riotransparencia.analytics.teto import teto_para
from riotransparencia.analytics.timeline import (
    SerieCompetencia,
    construir_eventos,
    resumo_janela,
)
from riotransparencia.api.errors import (
    ParametroInvalido,
    RecursoNaoEncontrado,
)
from riotransparencia.api.schemas import (
    ComparacaoAlvo,
    ComparacaoDiferencas,
    ComparacaoGrupo,
    ComparacaoResponse,
    PerfilPosicao,
    PerfilResponse,
    PerfilResumo,
    PerfilSerieItem,
    PerfilVinculo,
    TetoClassificacao,
    TetoInfo,
    TetoPorTipo,
    TetoResponse,
    TimelineEvento,
    TimelineJanela,
    TimelineResponse,
    TimelineResumo,
)
from riotransparencia.api.services.analytics_common import (
    _RE_MATRICULA,
    K_MINIMO_MAXIMO,
    METRICAS_COMPARACAO,
    _competencia_str,
    _condicao_area,
    _meta_orgao,
    _money,
    _orgao_case_sql,
    _resiliente,
)


class AnalyticsIndividuoMixin:
    """Comparação contextual, linha do tempo e perfil individual."""

    def comparacao(
        self,
        matricula: str,
        competencia: str | None,
        conjunto: str | None,
        grupo: str,
        metrica: str,
        k_minimo: int,
    ) -> ComparacaoResponse:
        """Compara um registro com um grupo de referência, com supressão por ``k``."""
        if _RE_MATRICULA.match(matricula or "") is None:
            raise ParametroInvalido(
                "matrícula deve ser texto de 1 a 32 caracteres "
                "(dígitos, letras, ponto, hífen ou sublinhado); zeros à esquerda são "
                "preservados e não há conversão para inteiro.",
                campo="matricula",
            )
        grupo = self._validar_grupo(grupo)
        metrica = self._validar_metrica_comparacao(metrica)
        if not 1 <= int(k_minimo) <= K_MINIMO_MAXIMO:
            raise ParametroInvalido(
                f"k_minimo deve estar entre 1 e {K_MINIMO_MAXIMO}.", campo="k_minimo"
            )
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        competencia = self._validar_competencia(competencia) if competencia else None
        chave = (
            "comparacao",
            matricula,
            competencia,
            conjunto_id,
            conjunto_versao,
            grupo,
            metrica,
            int(k_minimo),
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_comparacao(
                matricula,
                competencia,
                conjunto_id,
                conjunto_versao,
                grupo,
                metrica,
                int(k_minimo),
            ),
        )

    def _calcular_comparacao(
        self,
        matricula: str,
        competencia: str | None,
        conjunto_id: str,
        conjunto_versao: int,
        grupo: str,
        metrica: str,
        k_minimo: int,
    ) -> ComparacaoResponse:
        coluna = METRICAS_COMPARACAO[metrica]
        filtro_competencia = " AND competencia = ?" if competencia else ""
        parametros: list[Any] = [conjunto_id, conjunto_versao, matricula]
        if competencia:
            parametros.append(competencia)
        linhas = self.session.query(
            f"""
            SELECT competencia,
                   max({coluna}) AS valor,
                   count(*) AS registros,
                   count(DISTINCT sigla_ua) AS vinculos
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND matricula = ?
                   {filtro_competencia}
             GROUP BY competencia
             ORDER BY competencia DESC
             LIMIT 1
            """,
            parametros,
        )
        if not linhas:
            raise RecursoNaoEncontrado(
                "matrícula sem registro no conjunto e na competência solicitados.",
                campo="matricula",
            )
        competencia_alvo, valor_alvo, registros_alvo, vinculos_alvo = linhas[0]
        competencia_alvo = _competencia_str(competencia_alvo)
        # Unidade de referência determinística: menor SIGLA_UA entre os registros
        # de valor máximo (empates não dependem da ordem de varredura do DuckDB).
        unidade = self.session.query(
            f"""
            SELECT min(sigla_ua)
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND matricula = ?
               AND competencia = ? AND {coluna} = ?
            """,
            [conjunto_id, conjunto_versao, matricula, competencia_alvo, valor_alvo],
        )[0][0]
        mapeado = mapear(str(unidade))
        orgao_id = mapeado.orgao.id if mapeado.mapeado else "NAO-MAPEADO"
        area = mapeado.area

        if grupo == "orgao":
            condicao = f" AND {_orgao_case_sql()} = ?"
            parametros_grupo: list[Any] = [orgao_id]
            meta = _meta_orgao(orgao_id)
            rotulo = meta.nome if meta is not None else orgao_id
            grupo_id = orgao_id
        elif grupo == "area":
            condicao = _condicao_area(area)
            parametros_grupo = []
            rotulo = area
            grupo_id = area
        else:
            condicao = ""
            parametros_grupo = []
            rotulo = f"Conjunto {conjunto_id} inteiro"
            grupo_id = "geral"

        estatisticas = self.session.query(
            f"""
            SELECT count(*) AS n_registros,
                   count(DISTINCT matricula) AS n_matriculas,
                   sum({coluna}) AS soma,
                   avg({coluna}) AS media,
                   quantile_cont({coluna}, 0.5) AS mediana,
                   quantile_cont({coluna}, 0.25) AS p25,
                   quantile_cont({coluna}, 0.75) AS p75,
                   quantile_cont({coluna}, 0.90) AS p90,
                   quantile_cont({coluna}, 0.95) AS p95,
                   min({coluna}) AS minimo,
                   max({coluna}) AS maximo,
                   count(*) FILTER (WHERE {coluna} <= ?) AS abaixo_ou_igual
              FROM v_folha_conjunto
             WHERE conjunto_id = ? AND conjunto_versao = ? AND competencia = ?
                   {condicao}
            """,
            [valor_alvo, conjunto_id, conjunto_versao, competencia_alvo, *parametros_grupo],
        )[0]
        (
            n_registros,
            n_matriculas,
            soma,
            media,
            mediana,
            p25,
            p75,
            p90,
            p95,
            minimo,
            maximo,
            abaixo_ou_igual,
        ) = estatisticas
        n_registros = int(n_registros or 0)
        n_matriculas = int(n_matriculas or 0)
        # O grupo precisa de registros E matrículas distintas: com uma única
        # matrícula, mínimo/máximo/percentis seriam os valores de uma pessoa.
        suficiente = n_registros >= k_minimo and n_matriculas >= k_minimo
        avisos: list[str] = []
        if grupo == "area":
            avisos.extend(self._avisos_area(area))
        elif mapeado.orgao.inferida:
            avisos.append("area_inclui_classificacao_inferida")
        if int(vinculos_alvo or 0) > 1:
            avisos.append(f"multiplos_vinculos:{int(vinculos_alvo)}")
        if not suficiente:
            avisos.append("grupo_suprimido_por_k")
            if n_matriculas < k_minimo:
                avisos.append("grupo_com_poucas_matriculas")
        posicao: int | None = None
        percentil: float | None = None
        diferencas: ComparacaoDiferencas | None = None

        if suficiente:
            posicao = int(abaixo_ou_igual or 0)
            percentil = round(100 * posicao / n_registros, 2) if n_registros else None
            if mediana is not None:
                mediana_decimal = Decimal(str(mediana))
                absoluta = Decimal(str(valor_alvo)) - mediana_decimal
                # Percentual em relação a mediana negativa é enganoso; o valor
                # absoluto continua disponível e o percentual fica nulo.
                percentual = (
                    round(float(absoluta / mediana_decimal) * 100, 2)
                    if mediana_decimal > 0
                    else None
                )
                if mediana_decimal <= 0:
                    avisos.append("percentual_indisponivel_mediana_nao_positiva")
                diferencas = ComparacaoDiferencas(
                    absoluta=_money(absoluta),
                    percentual=percentual,
                )

        grupo_model = ComparacaoGrupo(
            tipo=grupo,  # type: ignore[arg-type]
            id=grupo_id,
            rotulo=rotulo,
            n_registros=n_registros,
            n_matriculas=n_matriculas,
            soma=_money(soma) if suficiente else None,
            media=_money(media) if suficiente else None,
            mediana=_money(mediana) if suficiente else None,
            p25=_money(p25) if suficiente else None,
            p75=_money(p75) if suficiente else None,
            p90=_money(p90) if suficiente else None,
            p95=_money(p95) if suficiente else None,
            minimo=_money(minimo) if suficiente else None,
            maximo=_money(maximo) if suficiente else None,
        )
        alvo = ComparacaoAlvo(
            valor=_money(valor_alvo) or "0",
            posicao=posicao,
            total=n_registros,
            percentil=percentil,
            registros=int(registros_alvo or 0),
        )

        envelope = self._envelope(
            [competencia_alvo],
            (conjunto_id, conjunto_versao),
            {
                "matricula": matricula,
                "competencia": competencia_alvo,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "grupo": grupo,
                "grupo_id": grupo_id,
                "metrica": metrica,
                "k_minimo": k_minimo,
                **self._filtros_mapeamento(area if grupo == "area" else None),
            },
            [
                (
                    "PORTA DETALHADA (D023): devolve o valor do alvo e agregados do "
                    "grupo; uso apenas local."
                ),
                (
                    "a unidade é o registro de pagamento; vínculos e multiplicidade de "
                    "chave não são consolidados (D025/D027)."
                ),
                (
                    "o alvo é o maior registro da matrícula na competência; a posição "
                    "compara esse registro com os demais registros do grupo."
                ),
                (
                    "a fonte não traz cargo, função ou situação funcional; o grupo de "
                    "referência não controla esses atributos."
                ),
                (
                    f"grupos com menos de {k_minimo} registros e de {k_minimo} "
                    "matrículas distintas têm estatísticas suprimidas para não sugerir "
                    "conclusões sobre amostras minúsculas."
                ),
                "diferença absoluta e percentual são calculadas em relação à mediana do grupo.",
                "matrícula igual não prova mesma pessoa; valor elevado não é irregularidade.",
            ],
        )
        return ComparacaoResponse(
            matricula=matricula,
            competencia=competencia_alvo,
            metrica=metrica,  # type: ignore[arg-type]
            alvo=alvo,
            grupo=grupo_model,
            diferencas=diferencas,
            suficiente=suficiente,
            k_minimo=k_minimo,
            motivo_insuficiencia=None if suficiente else "grupo_menor_que_k",
            envelope=envelope,
            avisos=avisos,
        )

    # ---------------------------------- 10c) linha do tempo observacional (§9.11)
    @_resiliente
    def timeline(
        self,
        matricula: str,
        conjunto: str | None,
        limite_competencias: int,
        limiar_variacao: Decimal | float | None,
    ) -> TimelineResponse:
        """Eventos observados de uma matrícula, sem inferir vínculo funcional."""
        if _RE_MATRICULA.match(matricula or "") is None:
            raise ParametroInvalido(
                "matrícula deve ser texto de 1 a 32 caracteres "
                "(dígitos, letras, ponto, hífen ou sublinhado); zeros à esquerda são "
                "preservados.",
                campo="matricula",
            )
        if not 1 <= int(limite_competencias) <= 70:
            raise ParametroInvalido(
                "limite_competencias deve estar entre 1 e 70.",
                campo="limite_competencias",
            )
        limiar = self._validar_limiar_variacao(limiar_variacao)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        chave = (
            "timeline",
            matricula,
            conjunto_id,
            conjunto_versao,
            int(limite_competencias),
            str(limiar),
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_timeline(
                matricula,
                conjunto_id,
                conjunto_versao,
                int(limite_competencias),
                limiar,
            ),
        )

    def _calcular_timeline(
        self,
        matricula: str,
        conjunto_id: str,
        conjunto_versao: int,
        limite_competencias: int,
        limiar: Decimal,
    ) -> TimelineResponse:
        linhas = self.session.query(
            """
            WITH alvo AS MATERIALIZED (
                SELECT competencia, sigla_ua, tipo_folha, valor_bruto, valor_liquido
                  FROM v_folha_conjunto
                 WHERE conjunto_id = ? AND conjunto_versao = ? AND matricula = ?
            ),
            competencias_alvo AS MATERIALIZED (
                SELECT DISTINCT competencia FROM alvo ORDER BY competencia DESC LIMIT ?
            ),
            base AS MATERIALIZED (
                SELECT a.* FROM alvo AS a
                  JOIN competencias_alvo AS c ON a.competencia = c.competencia
            )
            SELECT competencia,
                   sum(valor_bruto) AS valor_bruto,
                   sum(valor_liquido) AS valor_liquido,
                   count(*) AS registros,
                   list(DISTINCT sigla_ua) AS unidades,
                   list(DISTINCT tipo_folha) AS tipos_folha
              FROM base
             GROUP BY competencia
             ORDER BY competencia
            """,
            [conjunto_id, conjunto_versao, matricula, limite_competencias],
        )
        if not linhas:
            raise RecursoNaoEncontrado(
                "matrícula não encontrada no conjunto e na janela solicitada.",
                campo="matricula",
            )
        total_competencias = int(
            self.session.query(
                "SELECT count(DISTINCT competencia) FROM v_folha_conjunto "
                "WHERE conjunto_id = ? AND conjunto_versao = ? AND matricula = ?",
                [conjunto_id, conjunto_versao, matricula],
            )[0][0]
            or 0
        )
        series = [
            SerieCompetencia(
                competencia=_competencia_str(competencia),
                valor_bruto=Decimal(str(valor_bruto or 0)),
                valor_liquido=Decimal(str(valor_liquido or 0)),
                registros=int(registros or 0),
                unidades=tuple(sorted(str(item) for item in (unidades or []))),
                tipos_folha=tuple(sorted(str(item) for item in (tipos_folha or []))),
            )
            for competencia, valor_bruto, valor_liquido, registros, unidades, tipos_folha in linhas
        ]
        eventos_brutos, resumo_bruto = construir_eventos(series, limiar)
        janela_bruta = resumo_janela(series)
        eventos = [
            TimelineEvento(
                tipo=evento.tipo,  # type: ignore[arg-type]
                competencia=evento.competencia,
                valor_bruto=_money(evento.valor_bruto),
                valor_liquido=_money(evento.valor_liquido),
                registros=evento.registros,
                variacao_pct=evento.variacao_pct,
                ausentes=list(evento.ausentes),
                unidades=list(evento.unidades),
                tipos_folha=list(evento.tipos_folha),
                unidades_anteriores=list(evento.unidades_anteriores),
                unidades_atuais=list(evento.unidades_atuais),
                tipos_folha_anteriores=list(evento.tipos_folha_anteriores),
                tipos_folha_atuais=list(evento.tipos_folha_atuais),
            )
            for evento in eventos_brutos
        ]
        janela = TimelineJanela(
            primeira=str(janela_bruta["primeira"]),
            ultima=str(janela_bruta["ultima"]),
            competencias_observadas=int(janela_bruta["competencias_observadas"]),
            meses_no_intervalo=int(janela_bruta["meses_no_intervalo"]),
            meses_ausentes=int(janela_bruta["meses_ausentes"]),
            limite_competencias=limite_competencias,
        )
        resumo = TimelineResumo(
            mudancas_unidade=resumo_bruto.mudancas_unidade,
            mudancas_tipo_folha=resumo_bruto.mudancas_tipo_folha,
            lacunas=resumo_bruto.lacunas,
            variacoes_acima_limiar=resumo_bruto.variacoes_acima_limiar,
            competencias_com_multiplos_vinculos=(
                resumo_bruto.competencias_com_multiplos_vinculos
            ),
        )
        avisos = ["ausencia_de_registro_nao_confirma_desligamento"]
        if total_competencias > len(series):
            avisos.append(f"historico_limitado:{limite_competencias}")
        envelope = self._envelope(
            [item.competencia for item in series],
            (conjunto_id, conjunto_versao),
            {
                "matricula": matricula,
                "conjunto": conjunto_id,
                "conjunto_versao": conjunto_versao,
                "limite_competencias": limite_competencias,
                "limiar_variacao": str(limiar),
            },
            [
                (
                    "A linha do tempo é observacional: a fonte não traz admissão, "
                    "exoneração ou situação funcional."
                ),
                (
                    "ausência de registro em uma competência não confirma desligamento; "
                    "lacunas são apenas meses sem observação."
                ),
                (
                    "valores por competência são a soma dos registros da matrícula, "
                    "incluindo múltiplos vínculos; nada é consolidado entre matrículas."
                ),
                (
                    "variações comparam a observação anterior mesmo quando há lacuna; "
                    "a lacuna é reportada como evento separado."
                ),
                (
                    "mudanças de unidade e de tipo de folha comparam os conjuntos "
                    "observados, não uma designação funcional."
                ),
            ],
        )
        return TimelineResponse(
            matricula=matricula,
            janela=janela,
            resumo=resumo,
            eventos=eventos,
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
                SELECT nome, competencia, tipo_folha, sigla_ua, valor_bruto, valor_liquido,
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
            ),
            nomes AS (
                SELECT COALESCE(list(DISTINCT nome ORDER BY nome), []) AS nomes
                  FROM alvo
            ),
            nome_recente AS (
                SELECT nome
                  FROM alvo
                 ORDER BY competencia DESC, source_line DESC
                 LIMIT 1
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
                (SELECT count(DISTINCT competencia) FROM alvo) AS competencias_totais,
                (SELECT nomes FROM nomes) AS nomes_observados,
                (SELECT nome FROM nome_recente) AS nome_recente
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
        nomes_brutos = linha[5] or []
        nome_recente = str(linha[6]) if linha[6] is not None else None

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
                (
                    "nome exibido é o observado mais recente na janela e pode variar "
                    "entre competências; ele não identifica pessoa nem consolida vínculos."
                ),
            ],
        )
        return PerfilResponse(
            matricula=matricula,
            nome=nome_recente,
            nomes_observados=[str(nome) for nome in nomes_brutos],
            vinculos=vinculos,
            serie=serie,
            resumo=resumo,
            posicao=posicao,
            envelope=envelope,
            avisos=avisos,
        )


__all__ = ["AnalyticsIndividuoMixin"]
