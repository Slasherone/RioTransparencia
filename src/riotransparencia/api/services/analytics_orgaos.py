"""Recorte por órgão/área e evolução por órgão."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from riotransparencia.analytics.mapeamento import (
    MAPEAMENTO_VERSION,
    Orgao,
    mapear,
)
from riotransparencia.api.errors import (
    ParametroInvalido,
)
from riotransparencia.api.schemas import (
    CoberturaMapeamento,
    EvolucaoOrgaoResponse,
    EvolucaoOrgaoSerie,
    MapeamentoInfo,
    OrgaoItem,
    OrgaosResponse,
    SeriePonto,
)
from riotransparencia.api.services.analytics_common import (
    _PREFIXO_SQL,
    _RE_ORGAO_ID,
    METRICAS_EVOLUCAO,
    _categoria_cobertura,
    _competencia_str,
    _mapeamento_info,
    _meta_orgao,
    _money,
    _orgao_case_sql,
    _peso_orgao,
    _resiliente,
)


class AnalyticsOrgaosMixin:
    """Recorte por órgão/área e evolução por órgão."""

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
        precos: str = "nominal",
        referencia: str | None = None,
    ) -> EvolucaoOrgaoResponse:
        """Séries paralelas de até cinco órgãos no período."""
        if metrica not in METRICAS_EVOLUCAO:
            raise ParametroInvalido(f"métrica desconhecida: {metrica!r}.", campo="metrica")
        de, ate = self._validar_periodo(de, ate)
        conjunto_id, conjunto_versao = self._resolver_conjunto(conjunto)
        lista = self._parse_orgaos(orgaos)
        precos = self._validar_precos(precos)
        referencia = self._validar_referencia(referencia)
        chave = (
            "evolucao-orgao",
            conjunto_id,
            conjunto_versao,
            metrica,
            de,
            ate,
            tuple(lista),
            precos,
            referencia,
        )
        return self._cache.get_or_set(
            chave,
            lambda: self._calcular_evolucao_orgao(
                de, ate, conjunto_id, conjunto_versao, metrica, lista, precos, referencia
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
        precos: str = "nominal",
        referencia: str | None = None,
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
        correcao, avisos_correcao = self._correcao_info(
            precos, referencia, competencias, monetaria=monetaria, referencia_padrao=ate
        )
        if correcao.tipo == "real":
            series = [
                EvolucaoOrgaoSerie(
                    orgao_id=serie.orgao_id,
                    orgao=serie.orgao,
                    area=serie.area,
                    inferida=serie.inferida,
                    pontos=self._corrigir_pontos(list(serie.pontos), correcao),
                )
                for serie in series
            ]
        avisos = avisos_correcao + avisos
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
                "precos": correcao.tipo,
                "referencia": correcao.referencia,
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
                (
                    "a correção pelo IPCA é opcional; quando ativa, o bloco correcao "
                    "informa série, referência, fonte e data de obtenção."
                ),
                "valor elevado não é irregularidade (AGENTS.md §4).",
            ],
        )
        return EvolucaoOrgaoResponse(
            series=series, correcao=correcao, envelope=envelope, avisos=avisos
        )


__all__ = ["AnalyticsOrgaosMixin"]
