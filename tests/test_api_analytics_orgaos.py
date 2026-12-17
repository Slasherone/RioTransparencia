"""Recorte por órgão/área (`mapeamento_ua@1`) e filtro `area` nas rotas.

Base 100% sintética montada pelo pipeline ETL. O dataset cobre os cinco grupos
do mapeamento — Saúde (alta + inferida `S`), Educação (alta + inferida `E`),
Administração (alta + média), Outros e Não classificado — para conferir totais
à mão e provar que nenhum nome ou matrícula sai das rotas agregadas.
"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from analytics_fixtures import (
    NOME_1,
    NOME_2,
    NOME_3,
    NOME_4,
    NOME_5,
    NOME_6,
    NOME_7,
    NOME_8,
    NOME_9,
    NOME_10,
    NOME_11,
    NOME_12,
    chaves_json,
    criar_base,
    linha,
)
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions

# 202601 — 13 registros, soma bruta 17.500,00.
# Saúde: SMS 1.000 + SMS/SUBHUE 500 + RS 2.000 + S (inferida) 1.500 +
#        FUNPREVI (SMS) 700 + RS 300 = 6.000,00 (6 registros, 5 matrículas).
# Educação: E (inferida) 3.000 + FUNPREVI (SME) 2.500 = 5.500,00.
# Administração: GM 4.000 + PG 800 = 4.800,00.
# Outros: COMLURB 600,00.
# Não classificado: AS 400 + SC 200 = 600,00.
# A matrícula NOME_1 aparece em SMS e em RS: distinta por órgão, nunca somada.
ROWS_202601 = [
    linha(NOME_1, "00020001", "SMS", "NORMAL", "1000,00"),
    linha(NOME_2, "00020002", "SMS/SUBHUE", "NORMAL", "500,00"),
    linha(NOME_3, "00020003", "RS/PRE/NG-HMRG", "NORMAL", "2000,00"),
    linha(NOME_4, "00020004", "S/SUBHUE/CGE-1", "NORMAL", "1500,00"),
    linha(NOME_5, "00020005", "FUNPREVI (SMS)", "NORMAL", "700,00"),
    linha(NOME_6, "00020006", "E/10.10.001", "NORMAL", "3000,00"),
    linha(NOME_7, "00020007", "FUNPREVI (SME)", "NORMAL", "2500,00"),
    linha(NOME_8, "00020008", "GM/IG/DRH", "NORMAL", "4000,00"),
    linha(NOME_9, "00020009", "PG", "NORMAL", "800,00"),
    linha(NOME_10, "00020010", "COMLURB", "NORMAL", "600,00"),
    linha(NOME_11, "00020011", "AS/XYZ", "NORMAL", "400,00"),
    linha(NOME_12, "00020012", "SC/ABC", "NORMAL", "200,00"),
    linha(NOME_1, "00020001", "RS/PRE/NG-HMRG", "NORMAL", "300,00"),
]

# 202602 — 4 registros: SMS 1.200, E 3.500, AS 450 e GM 4.200.
ROWS_202602 = [
    linha(NOME_1, "00020001", "SMS", "NORMAL", "1200,00"),
    linha(NOME_6, "00030006", "E/10.10.001", "NORMAL", "3500,00"),
    linha(NOME_11, "00030011", "AS/XYZ", "NORMAL", "450,00"),
    linha(NOME_8, "00030008", "GM/IG/DRH", "NORMAL", "4200,00"),
]

DATASET = (("202601", ROWS_202601), ("202602", ROWS_202602))


@pytest.fixture()
def cliente(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings, DATASET)
    client = TestClient(create_app(settings))
    try:
        yield client
    finally:
        reset_sessions()


def _itens(corpo: dict) -> dict[str, dict]:
    return {item["orgao_id"]: item for item in corpo["orgaos"]}


def test_orgaos_contrato_e_agregacao_por_orgao(cliente) -> None:
    resposta = cliente.get("/api/analytics/orgaos?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert set(corpo) == {
        "competencia",
        "orgaos",
        "cobertura",
        "mapeamento",
        "envelope",
        "avisos",
    }
    assert corpo["competencia"] == "202601"
    assert corpo["mapeamento"] == {"id": "mapeamento_ua", "versao": "1"}
    assert set(corpo["cobertura"]) == {
        "mapeado_alta",
        "mapeado_media",
        "inferido",
        "nao_mapeado",
        "registros_total",
    }
    assert corpo["cobertura"] == {
        "mapeado_alta": 8,
        "mapeado_media": 1,
        "inferido": 2,
        "nao_mapeado": 2,
        "registros_total": 13,
    }
    # Soma dos itens = total; nada é omitido (inclusive NAO-MAPEADO).
    assert sum(item["registros"] for item in corpo["orgaos"]) == 13

    itens = _itens(corpo)
    assert set(itens) == {
        "SMS",
        "RIOSAUDE",
        "REDE-SAUDE",
        "SME",
        "REDE-ESCOLAR",
        "GMRIO",
        "PGM",
        "COMLURB",
        "NAO-MAPEADO",
    }
    # Ordem: registros decrescente; empate por orgao_id crescente.
    assert [item["orgao_id"] for item in corpo["orgaos"][:3]] == [
        "SMS",
        "NAO-MAPEADO",
        "RIOSAUDE",
    ]
    assert set(itens["SMS"]) == {
        "orgao_id",
        "orgao",
        "area",
        "confianca",
        "inferida",
        "registros",
        "matriculas_distintas",
        "soma_bruto",
        "participacao",
    }

    sms = itens["SMS"]
    assert sms["orgao"] == "Secretaria Municipal de Saúde"
    assert sms["area"] == "Saúde"
    assert sms["confianca"] == "alta"
    assert sms["inferida"] is False
    assert sms["registros"] == 3
    assert sms["matriculas_distintas"] == 3
    assert sms["soma_bruto"] == "2200.00"
    assert sms["participacao"] == pytest.approx(2200 / 17500, abs=1e-6)

    # NOME_1 tem linhas em SMS e em RS; a contagem distinta é por órgão.
    riosaude = itens["RIOSAUDE"]
    assert riosaude["registros"] == 2
    assert riosaude["matriculas_distintas"] == 2
    assert riosaude["soma_bruto"] == "2300.00"

    # Inferência explicitada e nunca apresentada como fato.
    rede_saude = itens["REDE-SAUDE"]
    assert rede_saude["area"] == "Saúde"
    assert rede_saude["inferida"] is True
    assert rede_saude["confianca"] == "baixa"
    assert rede_saude["registros"] == 1
    assert rede_saude["soma_bruto"] == "1500.00"

    rede_escolar = itens["REDE-ESCOLAR"]
    assert rede_escolar["area"] == "Educação"
    assert rede_escolar["inferida"] is True

    assert itens["SME"]["area"] == "Educação"
    assert itens["SME"]["inferida"] is False
    assert itens["PGM"]["confianca"] == "media"
    assert itens["COMLURB"]["area"] == "Outros"

    nao_mapeado = itens["NAO-MAPEADO"]
    assert nao_mapeado["orgao"] == "Não mapeado"
    assert nao_mapeado["area"] == "Não classificado"
    assert nao_mapeado["registros"] == 2
    assert nao_mapeado["matriculas_distintas"] == 2
    assert nao_mapeado["soma_bruto"] == "600.00"

    # Participações somam 1,0 (todos os órgãos, inclusive o não mapeado).
    assert sum(item["participacao"] for item in corpo["orgaos"]) == pytest.approx(
        1.0, abs=1e-6
    )
    assert corpo["envelope"]["filtros"]["mapeamento"] == {
        "id": "mapeamento_ua",
        "versao": "1",
    }
    assert "nao_mapeado_registros:2" in corpo["avisos"]
    assert "classificacao_inferida_registros:2" in corpo["avisos"]


def test_orgaos_com_conjunto_vazio_nao_inventa_itens(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/orgaos?competencia=202601&conjunto=complementos@1"
    ).json()
    assert corpo["orgaos"] == []
    assert corpo["cobertura"] == {
        "mapeado_alta": 0,
        "mapeado_media": 0,
        "inferido": 0,
        "nao_mapeado": 0,
        "registros_total": 0,
    }
    assert "conjunto_sem_registros:complementos@1" in corpo["avisos"]


def test_orgaos_nao_expoe_nome_nem_matricula(cliente) -> None:
    resposta = cliente.get("/api/analytics/orgaos?competencia=202601")
    assert resposta.status_code == 200
    assert NOME_1 not in resposta.text
    assert NOME_2 not in resposta.text
    assert "00020001" not in resposta.text
    chaves = chaves_json(resposta.json())
    assert "nome" not in chaves
    assert "matricula" not in chaves
    assert "cpf" not in chaves


def test_evolucao_orgao_series_paralelas_e_sem_dados(cliente) -> None:
    resposta = cliente.get(
        "/api/analytics/evolucao-orgao"
        "?de=202601&ate=202602&metrica=soma_bruto&orgaos=SMS,REDE-ESCOLAR,RIOTUR"
    )
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert [serie["orgao_id"] for serie in corpo["series"]] == [
        "SMS",
        "REDE-ESCOLAR",
        "RIOTUR",
    ]
    series = {serie["orgao_id"]: serie for serie in corpo["series"]}
    assert series["SMS"]["orgao"] == "Secretaria Municipal de Saúde"
    assert series["SMS"]["area"] == "Saúde"
    assert series["SMS"]["inferida"] is False
    assert series["SMS"]["pontos"] == [
        {"competencia": "202601", "valor": "2200.00"},
        {"competencia": "202602", "valor": "1200.00"},
    ]
    assert series["REDE-ESCOLAR"]["pontos"] == [
        {"competencia": "202601", "valor": "3000.00"},
        {"competencia": "202602", "valor": "3500.00"},
    ]
    # Órgão conhecido, sem dados no recorte: série vazia, nunca zero inventado.
    assert series["RIOTUR"]["pontos"] == []
    assert "orgao_sem_dados:RIOTUR" in corpo["avisos"]

    envelope = corpo["envelope"]
    assert envelope["conjunto"] == {"id": "folha_mensal", "versao": 1}
    assert envelope["competencias"] == ["202601", "202602"]
    assert envelope["filtros"]["metrica"] == "soma_bruto"
    assert envelope["filtros"]["mapeamento"] == {
        "id": "mapeamento_ua",
        "versao": "1",
    }


def test_evolucao_orgao_registros_e_nao_mapeado(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/evolucao-orgao"
        "?de=202601&ate=202602&metrica=registros&orgaos=NAO-MAPEADO"
    ).json()
    serie = corpo["series"][0]
    assert serie["area"] == "Não classificado"
    assert serie["pontos"] == [
        {"competencia": "202601", "valor": 2},
        {"competencia": "202602", "valor": 1},
    ]
    assert all(isinstance(ponto["valor"], int) for ponto in serie["pontos"])


def test_evolucao_orgao_desconhecido_volta_vazio_com_aviso(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/evolucao-orgao?de=202601&ate=202602&orgaos=INEXISTENTE"
    ).json()
    serie = corpo["series"][0]
    assert serie["orgao_id"] == "INEXISTENTE"
    assert serie["pontos"] == []
    assert "orgao_desconhecido:INEXISTENTE" in corpo["avisos"]
    assert "orgao_sem_dados:INEXISTENTE" in corpo["avisos"]


@pytest.mark.parametrize(
    "orgaos",
    ["SMS,REDE-ESCOLAR,GMRIO,COMLURB,SME,PGM", "SMS,,GMRIO", ""],
)
def test_evolucao_orgao_parametros_invalidos(cliente, orgaos) -> None:
    resposta = cliente.get(
        "/api/analytics/evolucao-orgao?de=202601&ate=202602"
        f"&orgaos={orgaos}"
    )
    assert resposta.status_code == 422
    assert resposta.json()["campo"] == "orgaos"


def test_filtro_area_resumo_confere_totais(cliente) -> None:
    total = cliente.get("/api/analytics/resumo?competencia=202601").json()
    assert total["registros"] == 13
    assert total["soma_bruto"] == "17500.00"

    esperado = {
        "Saúde": (6, "6000.00", 5),
        "Educação": (2, "5500.00", 2),
        "Administração": (2, "4800.00", 2),
        "Outros": (1, "600.00", 1),
        "Não classificado": (2, "600.00", 2),
    }
    somas = Decimal(0)
    for area, (registros, soma, matriculas) in esperado.items():
        corpo = cliente.get(
            "/api/analytics/resumo",
            params={"competencia": "202601", "area": area},
        ).json()
        assert corpo["registros"] == registros, area
        assert corpo["soma_bruto"] == soma, area
        assert corpo["matriculas_distintas"] == matriculas, area
        somas += Decimal(soma)
    assert sum(item[0] for item in esperado.values()) == total["registros"]
    assert somas == Decimal(total["soma_bruto"])


def test_filtro_area_ranking_so_traz_prefixos_da_area(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/ranking",
        params={"competencia": "202601", "limite": 50, "area": "Saúde"},
    ).json()
    assert len(corpo["itens"]) == 6
    assert [item["valor_bruto"] for item in corpo["itens"]] == [
        "2000.00",
        "1500.00",
        "1000.00",
        "700.00",
        "500.00",
        "300.00",
    ]
    prefixos = {"SMS", "RS", "S", "FUNPREVI (SMS)"}
    for item in corpo["itens"]:
        sigla = item["sigla_ua"]
        prefixo = "FUNPREVI (SMS)" if sigla.startswith("FUNPREVI") else sigla.split("/")[0]
        assert prefixo in prefixos


def test_filtro_area_supersalarios_confere_faixas_e_recorrencia(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/supersalarios",
        params={"competencia": "202601", "area": "Saúde", "faixas": "1000"},
    ).json()

    faixa = corpo["faixas"][0]
    assert faixa["limite"] == "1000.00"
    assert faixa["registros"] == 3
    assert faixa["matriculas_distintas"] == 3
    assert faixa["soma_bruto"] == "4500.00"
    # Total do recorte é o da área Saúde (6 registros, 6.000,00), não o geral.
    assert faixa["participacao_registros"] == pytest.approx(3 / 6, abs=1e-6)
    assert faixa["participacao_soma"] == pytest.approx(4500 / 6000, abs=1e-6)

    assert corpo["por_tipo"] == [
        {
            "tipo_folha": "NORMAL",
            "registros": 3,
            "matriculas_distintas": 3,
            "soma_bruto": "4500.00",
        }
    ]
    # A recorrência também é restrita à área: só 3 matrículas passam de 1.000.
    assert corpo["recorrencia"]["distribuicao"] == [
        {"vezes": 1, "matriculas": 2},
        {"vezes": 2, "matriculas": 1},
    ]
    assert corpo["recorrencia"]["maximo"] == 2
    assert corpo["recorrencia"]["matriculas_acima_alguma_vez"] == 3


def test_filtro_area_serie_educacao(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/serie",
        params={"de": "202601", "ate": "202602", "area": "Educação"},
    ).json()
    assert corpo["pontos"] == [
        {"competencia": "202601", "valor": 2},
        {"competencia": "202602", "valor": 1},
    ]
    assert "area_inclui_classificacao_inferida" in corpo["avisos"]


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/resumo?competencia=202601&area=Inexistente",
        "/api/analytics/serie?de=202601&ate=202601&area=Inexistente",
        "/api/analytics/ranking?competencia=202601&area=Inexistente",
        "/api/analytics/concentracao?competencia=202601&area=Inexistente",
        "/api/analytics/supersalarios?competencia=202601&area=Inexistente",
    ],
)
def test_area_invalida_422_com_problem_detail(cliente, url) -> None:
    resposta = cliente.get(url)
    assert resposta.status_code == 422
    corpo = resposta.json()
    assert corpo["tipo"] == "parametro_invalido"
    assert corpo["campo"] == "area"
    assert corpo["correlation_id"]
    assert "area" in corpo["detalhe"]


def test_envelope_declara_area_mapeamento_e_inferencia(cliente) -> None:
    saude = cliente.get(
        "/api/analytics/resumo",
        params={"competencia": "202601", "area": "Saúde"},
    ).json()
    assert saude["envelope"]["filtros"]["area"] == "Saúde"
    assert saude["envelope"]["filtros"]["mapeamento"] == {
        "id": "mapeamento_ua",
        "versao": "1",
    }
    assert "area_inclui_classificacao_inferida" in saude["avisos"]

    # Administração não tem prefixo inferido: nenhum aviso de inferência.
    adm = cliente.get(
        "/api/analytics/resumo",
        params={"competencia": "202601", "area": "Administração"},
    ).json()
    assert "area_inclui_classificacao_inferida" not in adm["avisos"]


def test_concentracao_e_registros_por_area(cliente) -> None:
    total = cliente.get(
        "/api/analytics/concentracao",
        params={"competencia": "202601"},
    ).json()
    saude = cliente.get(
        "/api/analytics/concentracao",
        params={"competencia": "202601", "area": "Saúde"},
    ).json()
    assert total["n_registros_base"] == 13
    assert saude["n_registros_base"] == 6
    assert saude["envelope"]["filtros"]["area"] == "Saúde"
    assert saude["envelope"]["filtros"]["mapeamento"] == {
        "id": "mapeamento_ua",
        "versao": "1",
    }
    assert "area_inclui_classificacao_inferida" in saude["avisos"]

    detalhe = cliente.get(
        "/api/analytics/concentracao/registros",
        params={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "recorte": "top1",
            "area": "Saúde",
            "limite": 50,
        },
    )
    assert detalhe.status_code == 200
    assert detalhe.headers.get("cache-control") == "no-store"
    corpo = detalhe.json()
    assert corpo["total"] == saude["n_registros_top1"]
    assert corpo["n_registros_base"] == 6
    prefixos = {"SMS", "RS", "S", "FUNPREVI (SMS)"}
    for item in corpo["itens"]:
        sigla = item["sigla_ua"]
        prefixo = "FUNPREVI (SMS)" if sigla.startswith("FUNPREVI") else sigla.split("/")[0]
        assert prefixo in prefixos


def test_supersalarios_registros_por_area_e_tipo(cliente) -> None:
    resposta = cliente.post(
        "/api/analytics/supersalarios/registros",
        json={
            "competencia": "202601",
            "conjunto": "folha_mensal@1",
            "piso": "1000",
            "area": "Saúde",
            "limite": 50,
        },
    )
    assert resposta.status_code == 200
    assert resposta.headers.get("cache-control") == "no-store"
    corpo = resposta.json()
    assert corpo["total"] == 3
    assert corpo["total_matriculas_distintas"] == 3
    assert corpo["envelope"]["filtros"]["area"] == "Saúde"
    assert "area_inclui_classificacao_inferida" in corpo["avisos"]
    prefixos = {"SMS", "RS", "S", "FUNPREVI (SMS)"}
    for item in corpo["itens"]:
        sigla = item["sigla_ua"]
        prefixo = "FUNPREVI (SMS)" if sigla.startswith("FUNPREVI") else sigla.split("/")[0]
        assert prefixo in prefixos
