"""Serviço de qualidade completa (Fase 8).

Combina três fontes já existentes, sem tocar nos CSVs brutos:

- inspeções ``inspection_<YYYYMM>.json`` (metadados agregados de schema,
  completude, unicidade, integridade e padrões);
- o resumo de qualidade do :class:`MetadataService` (contagens e duplicidades);
- consultas agregadas no DuckDB (consistência contábil do recorte publicado).

O serviço **não** produz uma nota arbitrária. Cada indicador declara status
(``avaliado``, ``parcial`` ou ``nao_avaliavel``), fórmula, referência e
limitações. Nenhum nome, matrícula ou valor individual é lido ou devolvido.
"""

from __future__ import annotations

import logging
import math
import statistics
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from riotransparencia.analytics import indicators
from riotransparencia.api.repositories.inspections import InspecaoSnapshot, InspectionRepository
from riotransparencia.api.schemas import QualidadeResponse
from riotransparencia.api.schemas_qualidade import ColunaQualidade, IndicadorAvaliado
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import open_session

logger = logging.getLogger(__name__)

_LIMITACAO_COMPLETUDE = "Valor ausente não é preenchido nem inferido."
_LIMITACAO_INTEGRIDADE = "Integridade de arquivo não mede qualidade semântica do dado."
_LIMITACAO_UNICIDADE = (
    "Duplicidades exatas são preservadas e contabilizadas; a métrica mede, não remove."
)


def _int(valor: Any) -> int | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _float(valor: Any) -> float | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(numero) else numero


def _arredondar(valor: float | None, casas: int = 6) -> float | None:
    return None if valor is None else round(valor, casas)


def _meses_entre(minimo: str, maximo: str) -> int:
    """Quantidade de meses no intervalo fechado ``AAAAMM``."""
    try:
        a, m = int(minimo[:4]), int(minimo[4:])
        b, n = int(maximo[:4]), int(maximo[4:])
    except (TypeError, ValueError):
        return 0
    return max(0, (b * 12 + n) - (a * 12 + m) + 1)


def _rotulo_padrao(padroes: dict[str, Any]) -> str | None:
    """Padrão com maior taxa média entre as colunas inspecionadas."""
    if not padroes:
        return None
    candidatos = [
        (nome, float(valor))
        for nome, valor in padroes.items()
        if isinstance(valor, (int, float)) and not isinstance(valor, bool)
    ]
    if not candidatos:
        return None
    nome, taxa = max(candidatos, key=lambda item: item[1])
    return f"{nome} ({taxa:.1%})" if taxa > 0 else None


class QualidadeService:
    """Avalia os indicadores de qualidade sobre o estado atual da base."""

    def __init__(self, settings: Settings, metadata: MetadataService) -> None:
        self._settings = settings
        self._metadata = metadata
        self._inspections = InspectionRepository(settings.metadata_dir)
        self._ultimo_snapshot: InspecaoSnapshot | None = None

    # -- API pública ------------------------------------------------------
    def completa(self) -> QualidadeResponse:
        """Resposta de ``GET /api/qualidade`` com indicadores e colunas extras."""
        base = self._metadata.qualidade()
        snapshot = self._inspections.snapshot()
        self._ultimo_snapshot = snapshot

        colunas = self._colunas(snapshot)
        indicadores = self._indicadores(base, snapshot)

        base.indicadores = indicadores
        base.colunas = colunas
        return base

    def indicadores(self) -> list[IndicadorAvaliado]:
        """Somente os indicadores avaliados (sem repetir a listagem completa)."""
        base = self._metadata.qualidade()
        snapshot = self._inspections.snapshot()
        return self._indicadores(base, snapshot)

    # -- colunas ----------------------------------------------------------
    @staticmethod
    def _colunas(snapshot: InspecaoSnapshot) -> list[ColunaQualidade]:
        agregado: dict[str, dict[str, Any]] = {}
        padroes_por_coluna: dict[str, list[dict[str, Any]]] = {}

        for inspecao in snapshot.registros.values():
            rows = _int(inspecao.get("rows")) or 0
            colunas = inspecao.get("columns")
            if not isinstance(colunas, list) or rows <= 0:
                continue
            for coluna in colunas:
                if not isinstance(coluna, dict):
                    continue
                campo = coluna.get("name")
                if not isinstance(campo, str) or not campo:
                    continue
                alvo = agregado.setdefault(
                    campo,
                    {
                        "tipos": Counter(),
                        "missing": 0,
                        "unicidade": [],
                        "competencias": 0,
                        "celulas": 0,
                    },
                )
                tipo = coluna.get("inferred_type")
                if isinstance(tipo, str) and tipo:
                    alvo["tipos"][tipo] += 1
                ausentes = _int(coluna.get("missing_count")) or 0
                alvo["missing"] += ausentes
                alvo["competencias"] += 1
                alvo["celulas"] += rows
                unicos = _int(coluna.get("unique_count"))
                if unicos is not None and rows:
                    alvo["unicidade"].append(min(1.0, max(0.0, unicos / rows)))
                padroes = coluna.get("patterns")
                if isinstance(padroes, dict):
                    padroes_por_coluna.setdefault(campo, []).append(padroes)

        resultado: list[ColunaQualidade] = []
        for campo, dados in agregado.items():
            celulas = int(dados["celulas"])
            completude = (
                _arredondar(1 - (int(dados["missing"]) / celulas))
                if celulas > 0
                else None
            )
            unicidade = (
                _arredondar(statistics.fmean(dados["unicidade"]))
                if dados["unicidade"]
                else None
            )
            padroes = padroes_por_coluna.get(campo, [])
            padrao = None
            if padroes:
                soma: dict[str, float] = {}
                for bloco in padroes:
                    for nome, taxa in bloco.items():
                        if isinstance(taxa, (int, float)) and not isinstance(taxa, bool):
                            soma[nome] = soma.get(nome, 0.0) + float(taxa)
                if soma:
                    padrao = _rotulo_padrao({k: v / len(padroes) for k, v in soma.items()})

            limitacoes = []
            if completude is not None and completude < 1:
                limitacoes.append(_LIMITACAO_COMPLETUDE)
            if campo.upper() == "MATRICULA":
                limitacoes.append(
                    "Identificador da folha: não prova pessoa natural e não é chave única de pessoa."
                )
            if campo.upper() in {"NOME", "MATRICULA"}:
                limitacoes.append("Campo sensível: nunca é exposto em rotas agregadas.")

            resultado.append(
                ColunaQualidade(
                    campo=campo,
                    tipo_inferido=dados["tipos"].most_common(1)[0][0] if dados["tipos"] else None,
                    competencias_avaliadas=int(dados["competencias"]),
                    completude=completude,
                    unicidade_media=unicidade,
                    padrao_dominante=padrao,
                    limitacoes=limitacoes,
                )
            )
        return sorted(resultado, key=lambda item: item.campo)

    # -- indicadores ------------------------------------------------------
    def _indicadores(
        self, base: QualidadeResponse, snapshot: InspecaoSnapshot
    ) -> list[IndicadorAvaliado]:
        resumo = base.resumo_global
        com_inspecao = int(resumo.competencias_com_inspecao or 0)
        integras = int(resumo.competencias_integras or 0)
        rows_total = int(resumo.rows_total or 0)
        missing_total = int(resumo.missing_total or 0)
        n_colunas = len(base.missing_por_coluna)
        celulas = rows_total * n_colunas

        integridade = integras / com_inspecao if com_inspecao else None
        completude = 1 - (missing_total / celulas) if celulas else None
        redundantes = int(resumo.duplicidades_linhas_redundantes_total or 0)
        unicidade = 1 - (redundantes / rows_total) if rows_total else None

        estabilidade, schema_dominante, competencias_schema = self._estabilidade_schema(snapshot)
        atualidade, referencia, lacunas, dias_atualidade = self._atualidade(snapshot)
        cobertura, meses_presentes, meses_esperados = self._cobertura(snapshot)
        consistencia, consistencia_detalhe, consistencia_status = self._consistencia()

        specs = {spec.id: spec for spec in indicators.listar() if spec.categoria == "qualidade"}

        def montar(
            indicador_id: str,
            *,
            taxa: float | None,
            contagem: int | None = None,
            referencia: str | None = None,
            detalhe: str | None = None,
            parcial: bool = False,
            status_override: str | None = None,
        ) -> IndicadorAvaliado:
            spec = specs[indicador_id]
            if status_override is not None:
                status = status_override
            elif taxa is None:
                status = "nao_avaliavel"
            elif parcial:
                status = "parcial"
            else:
                status = "avaliado"
            return IndicadorAvaliado(
                id=spec.id,
                versao=spec.versao,
                titulo=spec.titulo,
                definicao=spec.descricao,
                nivel=spec.nivel,
                categoria=spec.categoria,
                unidade=spec.unidade,
                formula=spec.formula,
                status=status,
                taxa=_arredondar(taxa),
                contagem=contagem,
                referencia=referencia,
                detalhe=detalhe,
                limitacoes=list(spec.limitacoes),
            )

        return [
            montar(
                "qualidade.integridade_arquivo",
                taxa=integridade,
                contagem=com_inspecao,
                detalhe=(
                    f"{integras} de {com_inspecao} competências com inspeção íntegra."
                    if com_inspecao
                    else "Nenhuma inspeção disponível."
                ),
            ),
            montar(
                "qualidade.completude",
                taxa=completude,
                contagem=missing_total,
                detalhe=(
                    f"{missing_total} células ausentes em {celulas} avaliadas."
                    if celulas
                    else "Sem colunas/registros para avaliar."
                ),
            ),
            montar(
                "qualidade.unicidade",
                taxa=unicidade,
                contagem=redundantes,
                detalhe=(
                    f"{redundantes} linhas redundantes preservadas em {rows_total} registros."
                    if rows_total
                    else "Sem registros para avaliar."
                ),
            ),
            montar(
                "qualidade.consistencia",
                taxa=consistencia,
                contagem=None,
                detalhe=consistencia_detalhe,
                parcial=consistencia_status == "parcial",
            ),
            montar(
                "qualidade.atualidade",
                taxa=None,
                contagem=dias_atualidade,
                referencia=referencia,
                detalhe=(
                    f"{atualidade} Lacunas no intervalo: {lacunas}."
                    if atualidade is not None
                    else "Sem competências para avaliar a atualidade."
                ),
                status_override="avaliado" if dias_atualidade is not None else "nao_avaliavel",
            ),
            montar(
                "qualidade.estabilidade_schema",
                taxa=estabilidade,
                contagem=competencias_schema,
                referencia=schema_dominante,
                detalhe=(
                    f"Schema dominante: {schema_dominante}."
                    if schema_dominante
                    else "Sem inspeções para comparar."
                ),
            ),
            montar(
                "qualidade.cobertura_historica",
                taxa=cobertura,
                contagem=meses_presentes,
                referencia=f"{meses_presentes}/{meses_esperados}" if meses_esperados else None,
                detalhe=(
                    f"{meses_presentes} de {meses_esperados} meses presentes no intervalo."
                    if meses_esperados
                    else "Sem competências para avaliar."
                ),
            ),
        ]

    @staticmethod
    def _estabilidade_schema(
        snapshot: InspecaoSnapshot,
    ) -> tuple[float | None, str | None, int]:
        assinaturas: list[tuple[str, ...]] = []
        for inspecao in snapshot.registros.values():
            colunas = inspecao.get("columns")
            if not isinstance(colunas, list):
                continue
            nomes = tuple(
                str(coluna.get("name"))
                for coluna in colunas
                if isinstance(coluna, dict) and coluna.get("name")
            )
            if nomes:
                assinaturas.append(nomes)
        if not assinaturas:
            return None, None, 0
        moda, quantidade = Counter(assinaturas).most_common(1)[0]
        dominante = " | ".join(moda)
        return quantidade / len(assinaturas), dominante, len(assinaturas)

    @staticmethod
    def _atualidade(
        snapshot: InspecaoSnapshot,
    ) -> tuple[str | None, str | None, int | None, int | None]:
        competencias = sorted(snapshot.registros)
        if not competencias:
            return None, None, None, None
        ultima = competencias[-1]
        try:
            ano, mes = int(ultima[:4]), int(ultima[4:])
            data_ultima = datetime(ano, mes, 1, tzinfo=UTC)
            agora = datetime.now(UTC)
            dias = max(0, (agora - data_ultima).days)
        except (TypeError, ValueError):
            return None, None, None, None
        esperados = _meses_entre(competencias[0], ultima)
        lacunas = max(0, esperados - len(competencias))
        return (
            f"Última competência {ultima}; {dias} dias desde o primeiro dia do mês de referência.",
            ultima,
            lacunas,
            dias,
        )

    @staticmethod
    def _cobertura(snapshot: InspecaoSnapshot) -> tuple[float | None, int, int]:
        competencias = sorted(snapshot.registros)
        if not competencias:
            return None, 0, 0
        esperados = _meses_entre(competencias[0], competencias[-1])
        presentes = len(competencias)
        return (presentes / esperados if esperados else None), presentes, esperados

    def _consistencia(self) -> tuple[float | None, str, str]:
        """Taxa de ``liquido_confere`` no recorte publicado mais recente."""
        try:
            session = open_session(self._settings)
            linhas = session.query(
                """
                SELECT count(*) AS registros,
                       sum(CASE WHEN liquido_confere THEN 1 ELSE 0 END) AS conferem
                  FROM v_desvio_liquido
                 WHERE competencia = (SELECT max(competencia) FROM v_desvio_liquido)
                """
            )
        except Exception as exc:  # noqa: BLE001 — dependência opcional
            logger.info("Consistência indisponível: %s", type(exc).__name__)
            return None, "DuckDB indisponível ou base não publicada.", "nao_avaliavel"
        if not linhas:
            return None, "Sem recorte publicado.", "nao_avaliavel"
        registros = _int(linhas[0][0]) or 0
        conferem = _int(linhas[0][1]) or 0
        if registros == 0:
            return None, "Sem registros no recorte publicado.", "nao_avaliavel"
        detalhe = (
            f"{conferem} de {registros} registros com bruto − descontos = líquido "
            "no recorte publicado mais recente (diagnóstico, sem correção)."
        )
        return conferem / registros, detalhe, "avaliado"


__all__ = ["QualidadeService"]
