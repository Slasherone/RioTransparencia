"""Paginação, ordenação e portas detalhadas de concentração/supersalários (D023)."""

from __future__ import annotations

import json

import pytest
from analytics_fixtures import NOME_1, NOME_2, NOME_4


def test_ranking_paginado_e_ordenacao_completa(cliente) -> None:
    primeira = cliente.get(
        "/api/analytics/ranking",
        params={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "limite": 2,
            "offset": 0,
            "ordem": "bruto",
        },
    )
    assert primeira.status_code == 200
    assert primeira.headers.get("cache-control") == "no-store"
    corpo = primeira.json()
    assert corpo["total"] == 5
    assert corpo["offset"] == 0
    assert corpo["limite"] == 2
    assert [item["posicao"] for item in corpo["itens"]] == [1, 2]
    assert [item["valor_bruto"] for item in corpo["itens"]] == ["59000.00", "45000.00"]

    segunda = cliente.get(
        "/api/analytics/ranking",
        params={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "limite": 2,
            "offset": 2,
            "ordem": "bruto",
        },
    ).json()
    assert [item["posicao"] for item in segunda["itens"]] == [3, 4]
    assert [item["valor_bruto"] for item in segunda["itens"]] == ["35000.00", "25000.00"]

    ultima = cliente.get(
        "/api/analytics/ranking",
        params={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "limite": 2,
            "offset": 4,
            "ordem": "bruto",
        },
    ).json()
    assert [item["posicao"] for item in ultima["itens"]] == [5]
    assert ultima["itens"][0]["valor_bruto"] == "10000.00"

    alem = cliente.get(
        "/api/analytics/ranking",
        params={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "limite": 2,
            "offset": 50,
        },
    ).json()
    assert alem["itens"] == []
    assert alem["total"] == 5

    nomes = cliente.get(
        "/api/analytics/ranking",
        params={"competencia": "202601", "limite": 10, "ordem": "nome"},
    ).json()
    nomes_lista = [item["nome"] for item in nomes["itens"]]
    assert nomes_lista == sorted(nomes_lista)

    liquidos = cliente.get(
        "/api/analytics/ranking",
        params={"competencia": "202601", "limite": 2, "ordem": "liquido"},
    ).json()
    assert [item["valor_liquido"] for item in liquidos["itens"]] == ["59000.00", "40000.00"]

    unidades = cliente.get(
        "/api/analytics/ranking",
        params={"competencia": "202601", "limite": 10, "ordem": "unidade"},
    ).json()
    uas = [item["sigla_ua"] for item in unidades["itens"]]
    assert uas == sorted(uas, key=str.lower)


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/ranking?competencia=202601&offset=-1",
        "/api/analytics/ranking?competencia=202601&offset=abc",
        "/api/analytics/ranking?competencia=202601&ordem=invalida",
    ],
)
def test_ranking_paginacao_invalida_422(cliente, url) -> None:
    assert cliente.get(url).status_code == 422


def test_concentracao_registros_reaproveita_limiar_e_pagina(cliente) -> None:
    agregado = cliente.get(
        "/api/analytics/concentracao",
        params={"competencia": "202601", "conjunto": "folha_mensal@1"},
    ).json()
    assert agregado["n_registros_top1"] == 1

    resposta = cliente.get(
        "/api/analytics/concentracao/registros",
        params={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "recorte": "top1",
            "limite": 50,
            "offset": 0,
        },
    )
    assert resposta.status_code == 200
    assert resposta.headers.get("cache-control") == "no-store"
    corpo = resposta.json()
    assert corpo["recorte"] == "top1"
    assert corpo["percentil"] == 99
    assert corpo["n_registros_base"] == 5
    assert corpo["total"] == agregado["n_registros_top1"]
    assert corpo["limiar"] == "58440.00"
    assert len(corpo["itens"]) == 1
    item = corpo["itens"][0]
    assert item["posicao"] == 1
    assert item["nome"] == NOME_4
    assert item["matricula"] == "00010004"
    assert item["valor_bruto"] == "59000.00"
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])

    fora = cliente.get(
        "/api/analytics/concentracao/registros",
        params={
            "competencia": "202601",
            "recorte": "top1",
            "limite": 50,
            "offset": 10,
        },
    ).json()
    assert fora["itens"] == []
    assert fora["total"] == 1

    recortes = {
        recorte: cliente.get(
            "/api/analytics/concentracao/registros",
            params={"competencia": "202601", "recorte": recorte, "limite": 50},
        ).json()
        for recorte in ("top1", "top5", "top10")
    }
    assert recortes["top1"]["total"] == recortes["top5"]["total"] == recortes["top10"]["total"] == 1
    assert recortes["top1"]["percentil"] == 99
    assert recortes["top5"]["percentil"] == 95
    assert recortes["top10"]["percentil"] == 90


@pytest.mark.parametrize(
    "params",
    [
        {"competencia": "202601", "recorte": "top2"},
        {"competencia": "202601", "recorte": "top1", "limite": 0},
        {"competencia": "202601", "recorte": "top1", "limite": 501},
        {"competencia": "202601", "recorte": "top1", "offset": -1},
        {"competencia": "202601", "recorte": "top1", "ordem": "invalida"},
    ],
)
def test_concentracao_registros_parametros_invalidos(cliente, params) -> None:
    assert cliente.get("/api/analytics/concentracao/registros", params=params).status_code == 422


def _post_supersalarios(cliente, **overrides):
    payload = {
        "competencia": "202601",
        "conjunto": "folha_mensal@1",
        "piso": "30000",
        "ordem": "bruto",
        "offset": 0,
        "limite": 50,
    }
    payload.update(overrides)
    return cliente.post("/api/analytics/supersalarios/registros", json=payload)


def test_supersalarios_registros_paginados_e_ordenados(cliente) -> None:
    resposta = _post_supersalarios(cliente, limite=2, offset=0)
    assert resposta.status_code == 200
    assert resposta.headers.get("cache-control") == "no-store"
    corpo = resposta.json()
    assert corpo["piso"] == "30000.00"
    assert corpo["total"] == 3
    assert corpo["total_matriculas_distintas"] == 3
    assert [item["posicao"] for item in corpo["itens"]] == [1, 2]
    assert [item["valor_bruto"] for item in corpo["itens"]] == ["59000.00", "45000.00"]
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])

    segunda = _post_supersalarios(cliente, limite=2, offset=2).json()
    assert [item["posicao"] for item in segunda["itens"]] == [3]
    assert segunda["itens"][0]["valor_bruto"] == "35000.00"

    por_liquido = _post_supersalarios(cliente, ordem="liquido", limite=3).json()
    assert [item["valor_liquido"] for item in por_liquido["itens"]] == [
        "59000.00",
        "40000.00",
        "34000.00",
    ]


def test_supersalarios_registros_busca_local_sem_eco_em_metadados(cliente) -> None:
    por_nome = _post_supersalarios(cliente, busca="SINTETICA_02").json()
    assert por_nome["total"] == 1
    assert por_nome["itens"][0]["nome"] == NOME_2
    assert por_nome["envelope"]["filtros"]["busca_aplicada"] is True
    assert "SINTETICA_02" not in json.dumps(por_nome["envelope"], ensure_ascii=False)

    por_matricula = _post_supersalarios(cliente, busca="00010004").json()
    assert por_matricula["total"] == 1
    assert por_matricula["itens"][0]["nome"] == NOME_4

    por_unidade = _post_supersalarios(cliente, busca="UA/B", piso="30000").json()
    assert por_unidade["total"] == 1
    assert {item["sigla_ua"] for item in por_unidade["itens"]} == {"UA/B"}

    tipo = _post_supersalarios(cliente, tipo_folha="PREVNORMAL").json()
    assert tipo["total"] == 0
    assert tipo["itens"] == []
    assert any(aviso.startswith("sem_registros_acima_do_piso") for aviso in tipo["avisos"])

    nome_1 = _post_supersalarios(cliente, busca=NOME_1, piso="20000").json()
    assert nome_1["total"] == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"piso": "0"},
        {"piso": "-1"},
        {"piso": "abc"},
        {"piso": "1e9"},
        {"competencia": "2026"},
        {"ordem": "invalida"},
        {"limite": 0},
        {"limite": 501},
        {"offset": -1},
        {"tipo_folha": "x" * 201},
        {"busca": "x" * 121},
        {"campo_extra": 1},
    ],
)
def test_supersalarios_registros_parametros_invalidos(cliente, overrides) -> None:
    assert _post_supersalarios(cliente, **overrides).status_code == 422


def test_anomalias_registros_off_set_total_e_liquido(cliente) -> None:
    primeira = cliente.get(
        "/api/analytics/anomalias/registros",
        params={
            "competencia": "202604",
            "conjunto": "folha_mensal@1",
            "metodo": "iqr",
            "limite": 10,
            "offset": 0,
        },
    )
    assert primeira.status_code == 200
    assert primeira.headers.get("cache-control") == "no-store"
    corpo = primeira.json()
    assert corpo["total_outliers"] == 1
    assert corpo["offset"] == 0
    assert corpo["ordem"] == "desvio"
    assert corpo["itens"][0]["valor_liquido"] == "100000.00"

    fora = cliente.get(
        "/api/analytics/anomalias/registros",
        params={
            "competencia": "202604",
            "conjunto": "folha_mensal@1",
            "metodo": "iqr",
            "limite": 10,
            "offset": 1,
        },
    ).json()
    assert fora["itens"] == []
    assert fora["total_outliers"] == 1

    por_nome = cliente.get(
        "/api/analytics/anomalias/registros",
        params={
            "competencia": "202604",
            "conjunto": "folha_mensal@1",
            "metodo": "iqr",
            "limite": 10,
            "ordem": "nome",
        },
    ).json()
    assert por_nome["ordem"] == "nome"

    invalida = cliente.get(
        "/api/analytics/anomalias/registros",
        params={
            "competencia": "202604",
            "conjunto": "folha_mensal@1",
            "metodo": "iqr",
            "ordem": "invalida",
        },
    )
    assert invalida.status_code == 422


def test_perfil_expoe_nome_observado_sem_perder_porta_detalhada(cliente) -> None:
    resposta = cliente.get(
        "/api/analytics/perfil",
        params={"matricula": "00010001", "conjunto": "folha_mensal@1"},
    )
    assert resposta.status_code == 200
    assert resposta.headers.get("cache-control") == "no-store"
    corpo = resposta.json()
    assert corpo["nome"] == NOME_1
    assert corpo["nomes_observados"] == [NOME_1]
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])
