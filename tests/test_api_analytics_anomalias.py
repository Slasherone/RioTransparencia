"""``GET /api/analytics/anomalias`` e ``/anomalias/registros``."""

from __future__ import annotations

import pytest
from analytics_fixtures import NOME_8, chaves_json


def _envelope(corpo: dict) -> None:
    envelope = corpo["envelope"]
    assert envelope["conjunto"] == {"id": "folha_mensal", "versao": 1}
    assert envelope["competencias"] == ["202604"]
    assert envelope["etl_run_ids"]
    assert envelope["limitacoes"]
    assert any("não é irregularidade" in texto for texto in envelope["limitacoes"])


def test_anomalias_iqr_referencia_e_contagem(cliente) -> None:
    resposta = cliente.get("/api/analytics/anomalias?competencia=202604&metodo=iqr")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["metodo"] == "iqr"
    assert corpo["limiar"] == 1.5
    assert corpo["total_registros"] == 6
    assert corpo["outliers"] == 1
    assert corpo["outliers_inferiores"] == 0
    assert corpo["outliers_superiores"] == 1
    assert corpo["taxa"] == pytest.approx(1 / 6, abs=1e-6)

    referencia = corpo["referencia"]
    assert referencia["n"] == 6
    assert referencia["q1"] == "2250.00"
    assert referencia["q3"] == "4750.00"
    assert referencia["iqr"] == "2500.00"
    assert referencia["limite_inferior"] == "-1500.00"
    assert referencia["limite_superior"] == "8500.00"
    assert referencia["desvio_tipo"] == "populacional"

    assert corpo["por_tipo"] == [
        {"tipo_folha": "NORMAL", "registros": 6, "outliers": 1}
    ]
    assert [
        (faixa["rotulo"], faixa["registros"], faixa["outliers"])
        for faixa in corpo["faixas_valor"]
    ] == [
        ("0-10000", 5, 0),
        ("10000-20000", 0, 0),
        ("20000-30000", 0, 0),
        ("30000-40000", 0, 0),
        ("40000-50000", 0, 0),
        ("50000+", 1, 1),
    ]
    _envelope(corpo)
    assert corpo["avisos"] == []


def test_anomalias_zscore_limiar_configuravel(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/anomalias?competencia=202604&metodo=zscore&limiar=1.5"
    ).json()
    assert corpo["metodo"] == "zscore"
    assert corpo["limiar"] == 1.5
    assert corpo["total_registros"] == 6
    assert corpo["outliers"] == 1
    assert corpo["referencia"]["media"] == "19166.67"
    assert corpo["referencia"]["desvio_padrao"] == "36172.81"
    assert corpo["referencia"]["limite_superior"] == "73425.88"
    _envelope(corpo)

    # Limiar maior alarga os limites: o valor de 100.000 deixa de ser outlier.
    sem = cliente.get(
        "/api/analytics/anomalias?competencia=202604&metodo=zscore&limiar=2.5"
    ).json()
    assert sem["outliers"] == 0
    assert sem["taxa"] == 0.0
    assert "sem_outliers_no_metodo:zscore" in sem["avisos"]


def test_anomalias_monotonico_ao_subir_limiar(cliente) -> None:
    contagens = [
        cliente.get(
            f"/api/analytics/anomalias?competencia=202604&metodo=zscore&limiar={limiar}"
        ).json()["outliers"]
        for limiar in (1, 1.5, 2, 3)
    ]
    assert contagens == sorted(contagens, reverse=True)
    assert contagens[0] >= contagens[-1]


def test_anomalias_padrao_e_iqr(cliente) -> None:
    padrao = cliente.get("/api/analytics/anomalias?competencia=202604").json()
    assert padrao["metodo"] == "iqr"
    assert padrao["limiar"] == 1.5


def test_anomalias_agregada_nao_expoe_nome_nem_matricula(cliente) -> None:
    resposta = cliente.get("/api/analytics/anomalias?competencia=202604&metodo=iqr")
    assert resposta.status_code == 200
    assert NOME_8 not in resposta.text
    assert "00010008" not in resposta.text
    chaves = chaves_json(resposta.json())
    assert "nome" not in chaves
    assert "matricula" not in chaves
    assert "cpf" not in chaves


def test_anomalias_registros_porta_detalhada_iqr(cliente) -> None:
    resposta = cliente.get(
        "/api/analytics/anomalias/registros?competencia=202604&metodo=iqr&limite=10"
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["metodo"] == "iqr"
    assert corpo["total_outliers"] == 1
    assert corpo["retornados"] == 1
    item = corpo["itens"][0]
    assert item["posicao"] == 1
    assert item["nome"] == NOME_8
    assert item["matricula"] == "00010008"
    assert item["tipo_folha"] == "NORMAL"
    assert item["valor_bruto"] == "100000.00"
    assert item["criterio"] == "iqr_acima"
    assert item["limite_aplicado"] == "8500.00"
    assert item["desvio"] == "91500.00"
    assert item["registros_na_chave"] == 1
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])


def test_anomalias_registros_zscore_e_limite(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/anomalias/registros"
        "?competencia=202604&metodo=zscore&limiar=1.5&limite=1"
    ).json()
    assert corpo["retornados"] == 1
    item = corpo["itens"][0]
    assert item["criterio"] == "zscore_acima"
    assert item["limite_aplicado"] == "73425.88"
    assert item["desvio"] == "26574.12"

    vazio = cliente.get(
        "/api/analytics/anomalias/registros"
        "?competencia=202604&metodo=zscore&limiar=2.5&limite=10"
    ).json()
    assert vazio["itens"] == []
    assert vazio["total_outliers"] == 0
    assert "sem_outliers_no_metodo:zscore" in vazio["avisos"]


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/anomalias?competencia=202604&metodo=percentil",
        "/api/analytics/anomalias?competencia=202604&limiar=0",
        "/api/analytics/anomalias?competencia=202604&limiar=11",
        "/api/analytics/anomalias/registros?competencia=202604&limite=0",
        "/api/analytics/anomalias/registros?competencia=202604&limite=501",
    ],
)
def test_anomalias_parametros_invalidos(cliente, url) -> None:
    assert cliente.get(url).status_code == 422


def test_anomalias_competencia_inexistente(cliente) -> None:
    assert cliente.get("/api/analytics/anomalias?competencia=209912").status_code == 404


def test_anomalias_conjunto_vazio_nao_quebra(cliente) -> None:
    # 202512 só tem NORMAL; complementos está vazio nessa competência.
    resposta = cliente.get(
        "/api/analytics/anomalias?competencia=202512&conjunto=complementos"
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["total_registros"] == 0
    assert corpo["outliers"] == 0
    assert corpo["taxa"] == 0.0
    assert corpo["referencia"]["n"] == 0
    assert corpo["referencia"]["limite_inferior"] is None
    assert corpo["referencia"]["limite_superior"] is None
    assert corpo["por_tipo"] == []
    assert all(faixa["registros"] == 0 for faixa in corpo["faixas_valor"])
    assert "conjunto_sem_registros:complementos@1" in corpo["avisos"]

    detalhe = cliente.get(
        "/api/analytics/anomalias/registros?competencia=202512&conjunto=complementos"
    ).json()
    assert detalhe["total_outliers"] == 0
    assert detalhe["itens"] == []
