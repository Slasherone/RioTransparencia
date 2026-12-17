"""Exportações gerais agregadas (Fase 10).

Exporta tabelas já calculadas pela API em CSV, XLSX e PDF. Regras:

- somente indicadores **agregados** do catálogo ``EXPORTAVEIS``;
- nenhum nome, matrícula ou valor individual;
- todo documento inclui título, indicador, filtros, fonte, data de geração,
  fórmula e limitações;
- o PDF/XLSX usam dependências opcionais já instaladas; CSV usa só a stdlib.
"""

from __future__ import annotations

import csv
import io
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from riotransparencia import APP_VERSION
from riotransparencia.analytics import indicators
from riotransparencia.api.errors import ParametroInvalido
from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.etl_audit import EtlAuditoriaService
from riotransparencia.api.services.qualidade import QualidadeService
from riotransparencia.core.config import Settings

logger = logging.getLogger(__name__)

FORMATOS = {"csv", "xlsx", "pdf"}


@dataclass(frozen=True)
class Secao:
    """Uma tabela do documento exportado."""

    titulo: str
    colunas: list[str]
    linhas: list[list[Any]] = field(default_factory=list)


@dataclass(frozen=True)
class Documento:
    """Documento exportável completo, com metadados e metodologia."""

    titulo: str
    indicador: str
    metadados: dict[str, Any]
    secoes: list[Secao]
    limitacoes: list[str]
    formula: str


def _valor(valor: Any) -> Any:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "sim" if valor else "não"
    if isinstance(valor, float):
        return round(valor, 6)
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, ensure_ascii=False, default=str)
    return valor


def _linha(dados: dict[str, Any], colunas: list[str]) -> list[Any]:
    return [_valor(dados.get(coluna)) for coluna in colunas]


class ExportacoesService:
    """Monta e renderiza documentos agregados a partir dos serviços existentes."""

    def __init__(
        self,
        settings: Settings,
        analytics: AnalyticsService,
        qualidade: QualidadeService,
        etl: EtlAuditoriaService,
    ) -> None:
        self._settings = settings
        self._analytics = analytics
        self._qualidade = qualidade
        self._etl = etl
        self._builders: dict[str, Callable[[dict[str, Any]], Documento]] = {
            "base.resumo": self._resumo,
            "base.serie": self._serie,
            "base.distribuicao": self._distribuicao,
            "base.orgaos": self._orgaos,
            "base.anomalias": self._anomalias,
            "base.teto": self._teto,
            "base.concentracao": self._concentracao,
            "base.composicao": self._composicao,
            "qualidade.indicadores": self._qualidade_indicadores,
            "qualidade.colunas": self._qualidade_colunas,
            "etl.runs": self._etl_runs,
            "registro.indicadores": self._registro_indicadores,
        }

    @property
    def indicadores(self) -> list[dict[str, str]]:
        """Catálogo de indicadores exportáveis (agregados)."""
        return [
            {
                "indicador": chave,
                "titulo": self._spec(chave).titulo if self._spec(chave) else chave,
            }
            for chave in sorted(self._builders)
        ]

    def exportar(
        self, *, indicador: str, formato: str, parametros: dict[str, Any] | None = None
    ) -> tuple[bytes, str, str]:
        if formato not in FORMATOS:
            raise ParametroInvalido(
                "formato deve ser csv, xlsx ou pdf.", campo="formato"
            )
        builder = self._builders.get(indicador)
        if builder is None:
            raise ParametroInvalido(
                "indicador não exportável. Use apenas indicadores agregados do catálogo.",
                campo="indicador",
            )
        params = parametros if isinstance(parametros, dict) else {}
        documento = builder(params)
        if formato == "csv":
            conteudo = self._csv(documento)
            media = "text/csv; charset=utf-8"
            extensao = "csv"
        elif formato == "xlsx":
            conteudo = self._xlsx(documento)
            media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            extensao = "xlsx"
        else:
            conteudo = self._pdf(documento)
            media = "application/pdf"
            extensao = "pdf"
        data = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        nome = f"rio_{indicador.replace('.', '_')}_{data}.{extensao}"
        return conteudo, media, nome

    # -- builders ---------------------------------------------------------
    @staticmethod
    def _spec(indicador: str):
        return indicators.obter(indicador)

    def _doc(
        self,
        indicador: str,
        *,
        titulo: str,
        metadados: dict[str, Any],
        secoes: list[Secao],
        limitacoes: list[str] | None = None,
        formula: str = "",
    ) -> Documento:
        spec = self._spec(indicador)
        base_meta = {
            "indicador": indicador,
            "versao": f"{spec.versao}" if spec else "1",
            "gerado_em": datetime.now(UTC).isoformat(),
            "aplicacao": f"Rio Transparência {APP_VERSION}",
            "fonte": "Portal da Transparência da Prefeitura do Rio de Janeiro",
            "nota": (
                "Valores agregados; nenhum nome, matrícula ou valor individual "
                "faz parte deste documento."
            ),
            **{chave: _valor(valor) for chave, valor in metadados.items()},
        }
        return Documento(
            titulo=titulo,
            indicador=indicador,
            metadados=base_meta,
            secoes=secoes,
            limitacoes=(limitacoes if limitacoes is not None else (list(spec.limitacoes) if spec else [])),
            formula=formula or (spec.formula if spec else ""),
        )

    def _resumo(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        conjunto = params.get("conjunto")
        area = params.get("area")
        dados = self._analytics.resumo(competencia, conjunto, area).model_dump(mode="json")
        colunas = [
            "competencia",
            "registros",
            "matriculas_distintas",
            "soma_bruto",
            "soma_liquido",
            "media_bruta",
            "mediana_bruta",
            "p75_bruta",
            "p90_bruta",
            "p95_bruta",
            "p99_bruta",
            "minimo_bruto",
            "maximo_bruto",
            "registros_liquido_negativo",
            "registros_chave_multipla",
        ]
        return self._doc(
            "base.resumo",
            titulo="Resumo da folha",
            metadados={"competencia": competencia, "conjunto": conjunto, "area": area},
            secoes=[Secao("Resumo", colunas, [_linha(dados, colunas)])],
        )

    def _serie(self, params: dict[str, Any]) -> Documento:
        conjunto = params.get("conjunto")
        metrica = str(params.get("metrica") or "soma_bruto")
        de = self._obrigatorio(params, "de")
        ate = self._obrigatorio(params, "ate")
        area = params.get("area")
        precos = str(params.get("precos") or "nominal")
        referencia = params.get("referencia")
        dados = self._analytics.serie(
            conjunto, metrica, de, ate, area, precos, referencia
        ).model_dump(mode="json")
        linhas = [
            [_valor(ponto.get("competencia")), _valor(ponto.get("valor"))]
            for ponto in dados.get("pontos") or []
        ]
        correcao = dados.get("correcao") or {}
        return self._doc(
            "base.serie",
            titulo=f"Série da folha — {metrica}",
            metadados={
                "conjunto": conjunto,
                "metrica": metrica,
                "de": de,
                "ate": ate,
                "area": area,
                "precos": precos,
                "referencia": referencia,
                "correcao": correcao.get("tipo"),
            },
            secoes=[Secao("Série", ["competencia", "valor"], linhas)],
        )

    def _distribuicao(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        conjunto = params.get("conjunto")
        faixas = params.get("faixas")
        dados = self._analytics.distribuicao(
            competencia, conjunto, faixas
        ).model_dump(mode="json")
        colunas = ["rotulo", "minimo", "maximo", "registros", "participacao"]
        linhas = [_linha(faixa, colunas) for faixa in dados.get("faixas") or []]
        percentis = dados.get("percentis") or {}
        secoes = [Secao("Faixas", colunas, linhas)]
        if percentis:
            secoes.append(
                Secao(
                    "Percentis",
                    ["p10", "p25", "p50", "p75", "p90", "p95", "p99"],
                    [_linha(percentis, ["p10", "p25", "p50", "p75", "p90", "p95", "p99"])],
                )
            )
        return self._doc(
            "base.distribuicao",
            titulo="Distribuição por faixas",
            metadados={"competencia": competencia, "conjunto": conjunto, "faixas": faixas},
            secoes=secoes,
        )

    def _orgaos(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        conjunto = params.get("conjunto")
        dados = self._analytics.orgaos(competencia, conjunto).model_dump(mode="json")
        colunas = [
            "orgao_id",
            "orgao",
            "area",
            "confianca",
            "inferida",
            "registros",
            "matriculas_distintas",
            "soma_bruto",
            "participacao",
        ]
        linhas = [_linha(item, colunas) for item in dados.get("orgaos") or []]
        cobertura = dados.get("cobertura") or {}
        return self._doc(
            "base.orgaos",
            titulo="Resumo por órgão/área",
            metadados={
                "competencia": competencia,
                "conjunto": conjunto,
                "cobertura": cobertura,
            },
            secoes=[Secao("Órgãos", colunas, linhas)],
        )

    def _anomalias(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        conjunto = params.get("conjunto")
        metodo = str(params.get("metodo") or "iqr")
        limiar = params.get("limiar")
        dados = self._analytics.anomalias(
            competencia,
            conjunto,
            metodo,
            float(limiar) if limiar is not None else None,
        ).model_dump(mode="json")
        referencia = dados.get("referencia") or {}
        resumo_cols = [
            "metodo",
            "limiar",
            "total_registros",
            "outliers",
            "outliers_inferiores",
            "outliers_superiores",
            "taxa",
        ]
        resumo = {**dados, **referencia}
        secoes = [
            Secao("Resumo", resumo_cols, [_linha(resumo, resumo_cols)]),
            Secao(
                "Referência",
                ["n", "limite_inferior", "limite_superior", "q1", "q3", "iqr", "media", "desvio_padrao"],
                [_linha(referencia, ["n", "limite_inferior", "limite_superior", "q1", "q3", "iqr", "media", "desvio_padrao"])],
            ),
            Secao(
                "Por tipo de folha",
                ["tipo_folha", "registros", "outliers"],
                [_linha(item, ["tipo_folha", "registros", "outliers"]) for item in dados.get("por_tipo") or []],
            ),
            Secao(
                "Faixas de valor",
                ["rotulo", "registros", "outliers"],
                [_linha(item, ["rotulo", "registros", "outliers"]) for item in dados.get("faixas_valor") or []],
            ),
        ]
        return self._doc(
            "base.anomalias",
            titulo="Anomalias estatísticas",
            metadados={
                "competencia": competencia,
                "conjunto": conjunto,
                "metodo": metodo,
                "limiar": dados.get("limiar"),
            },
            secoes=secoes,
        )

    def _teto(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        conjunto = params.get("conjunto")
        dados = self._analytics.teto(competencia, conjunto).model_dump(mode="json")
        teto = dados.get("teto") or {}
        classificacao = dados.get("classificacao") or {}
        resumo = {
            "competencia": dados.get("competencia"),
            "teto": teto.get("valor"),
            "vigencia_inicio": teto.get("vigencia_inicio"),
            "vigencia_fim": teto.get("vigencia_fim"),
            "norma": teto.get("norma"),
            "confianca": teto.get("confianca"),
            "valor_presumido": teto.get("valor_presumido"),
            "base_utilizada": dados.get("base_utilizada"),
            **classificacao,
        }
        colunas = [
            "competencia",
            "teto",
            "vigencia_inicio",
            "vigencia_fim",
            "norma",
            "confianca",
            "valor_presumido",
            "base_utilizada",
            "total",
            "acima_do_teto",
            "com_desconto_excedente_teto",
            "acima_e_com_desconto",
            "dentro",
        ]
        return self._doc(
            "base.teto",
            titulo="Teto constitucional — comparação indicativa",
            metadados={"competencia": competencia, "conjunto": conjunto},
            secoes=[
                Secao("Resumo", colunas, [_linha(resumo, colunas)]),
                Secao(
                    "Por tipo de folha",
                    ["tipo_folha", "registros", "acima_do_teto", "com_desconto_excedente_teto", "dentro"],
                    [
                        _linha(item, ["tipo_folha", "registros", "acima_do_teto", "com_desconto_excedente_teto", "dentro"])
                        for item in dados.get("por_tipo") or []
                    ],
                ),
            ],
        )

    def _concentracao(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        conjunto = params.get("conjunto")
        area = params.get("area")
        dados = self._analytics.concentracao(
            competencia, conjunto, area
        ).model_dump(mode="json")
        colunas = [
            "n_registros_base",
            "top1_pct",
            "top5_pct",
            "top10_pct",
            "n_registros_top1",
            "n_registros_top5",
            "n_registros_top10",
            "maior_registro_pct",
            "top5_registros_pct",
            "top10_registros_pct",
            "gini",
        ]
        lorenz = [
            _linha(item, ["fracao_populacao", "fracao_renda"])
            for item in dados.get("lorenz") or []
        ]
        return self._doc(
            "base.concentracao",
            titulo="Concentração remuneratória",
            metadados={"competencia": competencia, "conjunto": conjunto, "area": area},
            secoes=[
                Secao("Resumo", colunas, [_linha(dados, colunas)]),
                Secao("Curva de Lorenz", ["fracao_populacao", "fracao_renda"], lorenz),
            ],
        )

    def _composicao(self, params: dict[str, Any]) -> Documento:
        competencia = self._obrigatorio(params, "competencia")
        dados = self._analytics.composicao(competencia).model_dump(mode="json")
        colunas = ["tipo_folha", "registros", "soma_bruto", "participacao", "conjunto_id"]
        return self._doc(
            "base.composicao",
            titulo="Composição bruta",
            metadados={"competencia": competencia},
            secoes=[
                Secao(
                    "Tipos de folha",
                    colunas,
                    [_linha(item, colunas) for item in dados.get("tipos") or []],
                )
            ],
        )

    def _qualidade_indicadores(self, _params: dict[str, Any]) -> Documento:
        itens = self._qualidade.indicadores()
        colunas = ["id", "titulo", "status", "taxa", "contagem", "detalhe"]
        linhas = [_linha(item.model_dump(mode="json"), colunas) for item in itens]
        return self._doc(
            "qualidade.indicadores",
            titulo="Indicadores de qualidade",
            metadados={"indicadores": len(itens)},
            secoes=[Secao("Indicadores", colunas, linhas)],
        )

    def _qualidade_colunas(self, _params: dict[str, Any]) -> Documento:
        completa = self._qualidade.completa()
        colunas = [
            "campo",
            "tipo_inferido",
            "competencias_avaliadas",
            "completude",
            "unicidade_media",
            "padrao_dominante",
        ]
        linhas = [
            _linha(item.model_dump(mode="json"), colunas)
            for item in completa.colunas
        ]
        return self._doc(
            "qualidade.colunas",
            titulo="Qualidade por coluna",
            metadados={"colunas": len(linhas)},
            secoes=[Secao("Colunas", colunas, linhas)],
        )

    def _etl_runs(self, _params: dict[str, Any]) -> Documento:
        resposta = self._etl.listar_runs(limit=200)
        colunas = [
            "run_id",
            "status",
            "started_at",
            "finished_at",
            "duration_ms",
            "competencias_total",
            "competencias_ok",
            "competencias_unchanged",
            "competencias_falhas",
            "etl_version",
        ]
        linhas = [_linha(item.model_dump(mode="json"), colunas) for item in resposta.runs]
        return self._doc(
            "etl.runs",
            titulo="Auditoria do ETL — execuções",
            metadados={"total": resposta.total, "exportados": len(linhas)},
            secoes=[Secao("Execuções", colunas, linhas)],
        )

    def _registro_indicadores(self, _params: dict[str, Any]) -> Documento:
        colunas = [
            "id",
            "versao",
            "titulo",
            "nivel",
            "categoria",
            "conjunto",
            "politica_duplicidade",
            "tratamento_ipca",
            "formula",
        ]
        linhas = [_linha(spec.como_dict(), colunas) for spec in indicators.listar()]
        return self._doc(
            "registro.indicadores",
            titulo="Registro versionado de indicadores",
            metadados={"total": len(linhas)},
            secoes=[Secao("Indicadores", colunas, linhas)],
        )

    # -- renderizadores ---------------------------------------------------
    @staticmethod
    def _csv(documento: Documento) -> bytes:
        buffer = io.StringIO()
        escritor = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
        escritor.writerow([f"# {documento.titulo}"])
        for chave, valor in documento.metadados.items():
            escritor.writerow([f"# {chave}", valor])
        if documento.formula:
            escritor.writerow(["# formula", documento.formula])
        for limitacao in documento.limitacoes:
            escritor.writerow(["# limitacao", limitacao])
        for secao in documento.secoes:
            escritor.writerow([])
            escritor.writerow([f"# secao: {secao.titulo}"])
            escritor.writerow(secao.colunas)
            for linha in secao.linhas:
                escritor.writerow(linha)
        return buffer.getvalue().encode("utf-8")

    @staticmethod
    def _xlsx(documento: Documento) -> bytes:
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = "Metadados"
        ws.append(["Campo", "Valor"])
        for chave, valor in documento.metadados.items():
            ws.append([chave, str(valor)])
        if documento.formula:
            ws.append(["formula", documento.formula])
        for limitacao in documento.limitacoes:
            ws.append(["limitacao", limitacao])
        ws.column_dimensions["A"].width = 28
        ws.column_dimensions["B"].width = 100
        ws["A1"].font = Font(bold=True)
        ws["B1"].font = Font(bold=True)

        usados: set[str] = {"Metadados"}
        for indice, secao in enumerate(documento.secoes, start=1):
            titulo = (secao.titulo or f"Tabela {indice}")[:31]
            base = titulo
            contador = 2
            while titulo in usados:
                sufixo = f" ({contador})"
                titulo = (base[: 31 - len(sufixo)] + sufixo)
                contador += 1
            usados.add(titulo)
            sheet = wb.create_sheet(titulo)
            sheet.append(secao.colunas)
            for celula in sheet[1]:
                celula.font = Font(bold=True)
            for linha in secao.linhas:
                sheet.append([_valor(valor) for valor in linha])
            for coluna in sheet.columns:
                largura = max((len(str(c.value or "")) for c in coluna), default=12)
                sheet.column_dimensions[coluna[0].column_letter].width = min(max(largura + 2, 10), 60)
        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    @staticmethod
    def _pdf(documento: Documento) -> bytes:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import cm
        from reportlab.platypus import (
            Paragraph,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )

        buffer = io.BytesIO()
        largura_maxima = max((len(secao.colunas) for secao in documento.secoes), default=4)
        pagesize = landscape(A4) if largura_maxima > 6 else A4
        doc = SimpleDocTemplate(
            buffer,
            pagesize=pagesize,
            leftMargin=1.2 * cm,
            rightMargin=1.2 * cm,
            topMargin=1.2 * cm,
            bottomMargin=1.2 * cm,
            title=documento.titulo,
        )
        estilos = getSampleStyleSheet()
        pequeno = ParagraphStyle(
            "RioPequeno", parent=estilos["BodyText"], fontSize=7.5, leading=9
        )
        celula = ParagraphStyle(
            "RioCelula", parent=estilos["BodyText"], fontSize=6.8, leading=8
        )
        historia = [Paragraph(xml_escape(documento.titulo), estilos["Title"]), Spacer(1, 8)]
        metadados = [[Paragraph("Campo", pequeno), Paragraph("Valor", pequeno)]]
        for chave, valor in documento.metadados.items():
            metadados.append([Paragraph(xml_escape(str(chave)), pequeno), Paragraph(xml_escape(str(valor)), pequeno)])
        tabela_meta = Table(metadados, colWidths=[4.2 * cm, (doc.width - 4.2 * cm)])
        tabela_meta.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d6e5")),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef4fb")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        historia.extend([tabela_meta, Spacer(1, 8)])
        if documento.formula:
            historia.extend(
                [
                    Paragraph("Fórmula", estilos["Heading3"]),
                    Paragraph(xml_escape(documento.formula), pequeno),
                    Spacer(1, 6),
                ]
            )
        if documento.limitacoes:
            historia.append(Paragraph("Limitações", estilos["Heading3"]))
            for limitacao in documento.limitacoes:
                historia.append(Paragraph(f"• {xml_escape(limitacao)}", pequeno))
            historia.append(Spacer(1, 6))

        for secao in documento.secoes:
            historia.append(Paragraph(xml_escape(secao.titulo), estilos["Heading3"]))
            dados = [[Paragraph(xml_escape(str(coluna)), celula) for coluna in secao.colunas]]
            for linha in secao.linhas:
                dados.append([Paragraph(xml_escape(str(_valor(valor))), celula) for valor in linha])
            if len(dados) == 1:
                historia.append(Paragraph("Sem linhas.", pequeno))
            else:
                largura = doc.width / max(1, len(secao.colunas))
                tabela = Table(dados, colWidths=[largura] * len(secao.colunas), repeatRows=1)
                tabela.setStyle(
                    TableStyle(
                        [
                            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#c9d6e5")),
                            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef4fb")),
                            ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ]
                    )
                )
                historia.append(tabela)
            historia.append(Spacer(1, 8))
        doc.build(historia)
        return buffer.getvalue()

    @staticmethod
    def _obrigatorio(params: dict[str, Any], chave: str) -> str:
        valor = params.get(chave)
        if not valor:
            raise ParametroInvalido(f"parâmetro obrigatório ausente: {chave}", campo=chave)
        return str(valor)


__all__ = ["FORMATOS", "Documento", "ExportacoesService", "Secao"]
