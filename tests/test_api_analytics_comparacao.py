"""``GET /api/analytics/comparacao`` — comparação contextual com supressão por k."""

from __future__ import annotations

import pytest
from analytics_fixtures import chaves_json


def test_comparacao_por_orgao_com_estatisticas(cliente) -> None:
    resposta = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202601"
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["matricula"] == "00010001"
    assert corpo["competencia"] == "202601"
    assert corpo["metrica"] == "bruto"
    assert corpo["suficiente"] is True
    assert corpo["motivo_insuficiencia"] is None
    assert corpo["alvo"] == {
        "valor": "25000.00",
        "posicao": 2,
        "total": 5,
        "percentil": 40.0,
        "registros": 1,
        "agregacao": "maior_registro_da_matricula",
    }
    grupo = corpo["grupo"]
    assert grupo["tipo"] == "orgao"
    assert grupo["id"] == "NAO-MAPEADO"
    assert grupo["unidade"] == "registro_pagamento"
    assert grupo["n_registros"] == 5
    assert grupo["n_matriculas"] == 5
    assert grupo["soma"] == "174000.00"
    assert grupo["media"] == "34800.00"
    assert grupo["mediana"] == "35000.00"
    assert grupo["p25"] == "25000.00"
    assert grupo["p75"] == "45000.00"
    assert grupo["minimo"] == "10000.00"
    assert grupo["maximo"] == "59000.00"
    assert corpo["diferencas"] == {"absoluta": "-10000.00", "percentual": -28.57}
    assert corpo["envelope"]["competencias"] == ["202601"]
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])
    assert any("menos de 5 registros" in texto for texto in corpo["envelope"]["limitacoes"])


def test_comparacao_suprime_grupo_menor_que_k(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202601&k_minimo=10"
    ).json()
    assert corpo["suficiente"] is False
    assert corpo["motivo_insuficiencia"] == "grupo_menor_que_k"
    assert corpo["alvo"]["posicao"] is None
    assert corpo["alvo"]["percentil"] is None
    assert corpo["alvo"]["total"] == 5
    assert corpo["diferencas"] is None
    for campo in (
        "soma",
        "media",
        "mediana",
        "p25",
        "p75",
        "p90",
        "p95",
        "minimo",
        "maximo",
    ):
        assert corpo["grupo"][campo] is None
    assert "grupo_suprimido_por_k" in corpo["avisos"]


def test_comparacao_por_area_e_geral(cliente) -> None:
    area = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202601&grupo=area"
    ).json()
    assert area["grupo"]["tipo"] == "area"
    assert area["grupo"]["id"] == "Não classificado"
    assert area["grupo"]["n_registros"] == 5
    assert "area_inclui_classificacao_inferida" not in area["avisos"]

    geral = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202601&grupo=geral"
    ).json()
    assert geral["grupo"]["id"] == "geral"
    assert geral["grupo"]["rotulo"] == "Conjunto folha_mensal inteiro"
    assert geral["grupo"]["n_registros"] == 5


def test_comparacao_metrica_liquida(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202601"
        "&metrica=liquido"
    ).json()
    assert corpo["metrica"] == "liquido"
    assert corpo["alvo"]["valor"] == "25000.00"
    assert corpo["grupo"]["soma"] == "168000.00"


def test_comparacao_suprime_grupo_com_poucas_matriculas(cliente) -> None:
    # Dois registros da mesma matrícula (chave múltipla): n_registros=2, mas
    # n_matriculas=1. Com k=2, o grupo continua insuficiente porque os
    # percentis seriam os valores de uma única pessoa.
    corpo = cliente.get(
        "/api/analytics/comparacao?matricula=00010014&competencia=202605&k_minimo=2"
    ).json()
    assert corpo["suficiente"] is False
    assert corpo["motivo_insuficiencia"] == "grupo_menor_que_k"
    assert corpo["grupo"]["n_registros"] == 2
    assert corpo["grupo"]["n_matriculas"] == 1
    assert corpo["alvo"]["registros"] == 2
    assert corpo["alvo"]["posicao"] is None
    assert corpo["alvo"]["percentil"] is None
    assert corpo["diferencas"] is None
    assert "grupo_com_poucas_matriculas" in corpo["avisos"]
    assert "grupo_suprimido_por_k" in corpo["avisos"]


def test_comparacao_preserva_multiplicidade_com_k_explicito(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/comparacao?matricula=00010014&competencia=202605&k_minimo=1"
    ).json()
    assert corpo["suficiente"] is True
    assert corpo["alvo"]["valor"] == "2000.00"
    assert corpo["alvo"]["registros"] == 2
    assert corpo["alvo"]["posicao"] == 2
    assert corpo["alvo"]["percentil"] == 100.0
    assert corpo["grupo"]["n_registros"] == 2
    assert corpo["grupo"]["n_matriculas"] == 1
    assert "multiplos_vinculos" not in corpo["avisos"]


def test_comparacao_nao_expoe_nomes_nem_terceiros(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202601"
    ).json()
    assert "nome" not in chaves_json(corpo)
    texto = str(corpo)
    assert "PESSOA_SINTETICA" not in texto
    # Só a matrícula do próprio alvo aparece (no campo de topo e no envelope).
    assert texto.count("00010001") == 2


def test_comparacao_404_matricula_sem_registro_na_competencia(cliente) -> None:
    resposta = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202604"
    )
    assert resposta.status_code == 404
    assert resposta.json()["campo"] == "matricula"


def test_comparacao_404_competencia_inexistente(cliente) -> None:
    resposta = cliente.get(
        "/api/analytics/comparacao?matricula=00010001&competencia=202699"
    )
    assert resposta.status_code == 404
    assert resposta.json()["campo"] == "competencia"


def test_comparacao_404_matricula_inexistente(cliente) -> None:
    resposta = cliente.get("/api/analytics/comparacao?matricula=00019999")
    assert resposta.status_code == 404
    assert resposta.json()["campo"] == "matricula"


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/comparacao?matricula=00010001&grupo=foo",
        "/api/analytics/comparacao?matricula=00010001&metrica=nome",
        "/api/analytics/comparacao?matricula=00010001&k_minimo=0",
        "/api/analytics/comparacao?matricula=00010001&k_minimo=101",
        "/api/analytics/comparacao?matricula=00010001&competencia=2026-01",
        "/api/analytics/comparacao?matricula=",
    ],
)
def test_comparacao_parametros_invalidos(cliente, url) -> None:
    assert cliente.get(url).status_code == 422
