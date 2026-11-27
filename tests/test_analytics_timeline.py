"""Linha do tempo observacional: funções puras (sem DuckDB, sem dados reais)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from riotransparencia.analytics.timeline import (
    SerieCompetencia,
    competencias_ausentes,
    construir_eventos,
    meses_no_intervalo,
    resumo_janela,
    variacao_percentual,
)


def _serie(
    competencia: str,
    bruto: str,
    *,
    liquido: str | None = None,
    unidades: tuple[str, ...] = ("UA/A",),
    tipos: tuple[str, ...] = ("NORMAL",),
    registros: int = 1,
) -> SerieCompetencia:
    return SerieCompetencia(
        competencia=competencia,
        valor_bruto=Decimal(bruto),
        valor_liquido=Decimal(liquido or bruto),
        registros=registros,
        unidades=unidades,
        tipos_folha=tipos,
    )


def test_meses_entre_e_ausentes() -> None:
    assert meses_no_intervalo("202512", "202603") == 4
    assert competencias_ausentes("202512", "202603") == ("202601", "202602")
    assert competencias_ausentes("202601", "202602") == ()
    assert competencias_ausentes("202603", "202601") == ()


def test_variacao_percentual_nao_inventa_base_zero() -> None:
    assert variacao_percentual(Decimal(100), Decimal(125)) == 25.0
    assert variacao_percentual(Decimal(100), Decimal(90)) == -10.0
    assert variacao_percentual(Decimal(0), Decimal(10)) is None


def test_eventos_de_mudanca_de_unidade_e_variacao() -> None:
    series = [
        _serie("202512", "100"),
        _serie("202601", "125"),
        _serie("202602", "100", unidades=("UA/B",)),
    ]
    eventos, resumo = construir_eventos(series, Decimal(20))
    tipos = [evento.tipo for evento in eventos]
    assert tipos == [
        "primeira_observacao",
        "variacao_remuneratoria",
        "mudanca_unidade",
        "variacao_remuneratoria",
        "ultima_observacao",
    ]
    mudanca = next(evento for evento in eventos if evento.tipo == "mudanca_unidade")
    assert mudanca.unidades_anteriores == ("UA/A",)
    assert mudanca.unidades_atuais == ("UA/B",)
    variacao = next(evento for evento in eventos if evento.tipo == "variacao_remuneratoria")
    assert variacao.variacao_pct == 25.0
    assert resumo.mudancas_unidade == 1
    assert resumo.variacoes_acima_limiar == 2


def test_lacuna_e_evento_separado_e_nao_desligamento() -> None:
    series = [_serie("202601", "100"), _serie("202604", "200")]
    eventos, resumo = construir_eventos(series, Decimal(50))
    lacuna = next(evento for evento in eventos if evento.tipo == "lacuna")
    assert lacuna.competencia == "202602"
    assert lacuna.ausentes == ("202602", "202603")
    assert resumo.lacunas == 1
    assert resumo.variacoes_acima_limiar == 1
    assert any(evento.tipo == "ultima_observacao" for evento in eventos)


def test_mudanca_de_tipo_de_folha() -> None:
    series = [
        _serie("202601", "100", tipos=("NORMAL",)),
        _serie("202602", "100", tipos=("NORMAL", "PREVNORMAL")),
    ]
    eventos, resumo = construir_eventos(series, Decimal(30))
    mudanca = next(evento for evento in eventos if evento.tipo == "mudanca_tipo_folha")
    assert mudanca.tipos_folha_anteriores == ("NORMAL",)
    assert mudanca.tipos_folha_atuais == ("NORMAL", "PREVNORMAL")
    assert resumo.mudancas_tipo_folha == 1


def test_multiplos_vinculos_na_primeira_observacao() -> None:
    series = [_serie("202601", "100", unidades=("UA/A", "UA/B"), registros=2)]
    eventos, resumo = construir_eventos(series, Decimal(30))
    tipos = [evento.tipo for evento in eventos]
    assert "multiplos_vinculos" in tipos
    assert resumo.competencias_com_multiplos_vinculos == 1


def test_competencia_duplicada_falha() -> None:
    with pytest.raises(ValueError):
        construir_eventos([_serie("202601", "1"), _serie("202601", "2")], Decimal(10))


def test_resumo_janela() -> None:
    series = [_serie("202601", "1"), _serie("202603", "2")]
    janela = resumo_janela(series)
    assert janela == {
        "primeira": "202601",
        "ultima": "202603",
        "competencias_observadas": 2,
        "meses_no_intervalo": 3,
        "meses_ausentes": 1,
    }
