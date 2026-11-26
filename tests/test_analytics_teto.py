"""Tabela de vigência do teto municipal (função pura, sem I/O)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from itertools import pairwise

import pytest

from riotransparencia.analytics.teto import TABELA_ID, TABELA_VERSAO, VIGENCIAS, teto_para


@pytest.mark.parametrize(
    ("competencia", "valor", "norma"),
    [
        ("202101", "31914.03", "Lei 3.881/2004"),
        ("202311", "31914.03", "Lei 3.881/2004"),
        # Virada no meio do mês: a regra usa o valor do ÚLTIMO dia.
        ("202312", "33828.87", "Lei 8.227/2023"),
        ("202401", "33828.87", "Lei 8.227/2023"),
        # Nova virada em 01/02/2024.
        ("202402", "35743.71", "Lei 8.227/2023"),
        ("202501", "35743.71", "Lei 8.227/2023"),
        # Nova virada em 01/02/2025.
        ("202502", "37658.61", "Lei 8.227/2023"),
        ("202512", "37658.61", "Lei 8.227/2023"),
        ("202601", "37658.61", "Lei 8.227/2023"),
        ("202610", "37658.61", "Lei 8.227/2023"),
    ],
)
def test_teto_por_vigencia(competencia: str, valor: str, norma: str) -> None:
    vigente = teto_para(competencia)
    assert vigente.valor == Decimal(valor)
    assert vigente.norma == norma
    assert vigente.competencia == competencia


def test_competencia_aceita_inteiro_e_texto() -> None:
    assert teto_para(202402).valor == teto_para("202402").valor == Decimal("35743.71")


def test_viradas_de_vigencia_exatas() -> None:
    assert teto_para("202312").vigencia_inicio == date(2023, 12, 13)
    assert teto_para("202312").vigencia_fim == date(2024, 1, 31)
    assert teto_para("202401").vigencia_fim == date(2024, 1, 31)
    assert teto_para("202402").vigencia_inicio == date(2024, 2, 1)
    assert teto_para("202501").vigencia_fim == date(2025, 1, 31)
    assert teto_para("202502").vigencia_inicio == date(2025, 2, 1)
    assert teto_para("202502").vigencia_fim is None


def test_regra_do_ultimo_dia() -> None:
    # 202312 termina em 31/12/2023, já sob a vigência iniciada em 13/12.
    assert teto_para("202312").referencia == date(2023, 12, 31)
    # 202402 é bissexto.
    assert teto_para("202402").referencia == date(2024, 2, 29)


def test_valor_presumido_somente_em_2026() -> None:
    assert teto_para("202512").valor_presumido is False
    assert teto_para("202601").valor_presumido is True
    assert teto_para("202610").valor_presumido is True
    assert teto_para("202601").confianca == "media"


def test_confianca_da_primeira_vigencia() -> None:
    assert teto_para("202101").confianca == "media_alta"


def test_tabela_versionada() -> None:
    assert TABELA_ID == "teto_municipal"
    assert TABELA_VERSAO == 1
    assert [vigencia.valor for vigencia in VIGENCIAS] == [
        Decimal("31914.03"),
        Decimal("33828.87"),
        Decimal("35743.71"),
        Decimal("37658.61"),
    ]
    # Vigências contíguas e sem sobreposição.
    for anterior, seguinte in pairwise(VIGENCIAS):
        assert anterior.fim is not None
        assert anterior.fim < seguinte.inicio


@pytest.mark.parametrize("competencia", ["2026", "20261", "202613", "202600", "abc", ""])
def test_competencia_invalida(competencia: str) -> None:
    with pytest.raises(ValueError):
        teto_para(competencia)


def test_competencia_antes_da_tabela() -> None:
    with pytest.raises(ValueError):
        teto_para("200301")
