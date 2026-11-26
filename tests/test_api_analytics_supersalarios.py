"""``GET /api/analytics/supersalarios`` — faixas, por tipo e recorrência."""

from __future__ import annotations

import pytest
from analytics_fixtures import NOME_1, NOME_2, chaves_json


def _envelope(corpo: dict) -> None:
    envelope = corpo["envelope"]
    assert envelope["conjunto"] == {"id": "folha_mensal", "versao": 1}
    assert envelope["competencias"] == sorted(envelope["competencias"])
    assert "202601" in envelope["competencias"]
    assert envelope["etl_run_ids"]
    assert envelope["gerado_em"]
    assert envelope["limitacoes"]
    assert envelope["filtros"]["comparacao"] == "valor_bruto_maior_ou_igual"


def test_supersalarios_faixas_exatas(cliente) -> None:
    resposta = cliente.get("/api/analytics/supersalarios?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["competencia"] == "202601"
    assert [faixa["limite"] for faixa in corpo["faixas"]] == [
        "20000.00",
        "30000.00",
        "40000.00",
        "50000.00",
    ]
    assert [faixa["rotulo"] for faixa in corpo["faixas"]] == [
        "a_partir_de_20000.00",
        "a_partir_de_30000.00",
        "a_partir_de_40000.00",
        "a_partir_de_50000.00",
    ]
    assert [faixa["registros"] for faixa in corpo["faixas"]] == [4, 3, 2, 1]
    assert [faixa["matriculas_distintas"] for faixa in corpo["faixas"]] == [4, 3, 2, 1]
    assert [faixa["soma_bruto"] for faixa in corpo["faixas"]] == [
        "164000.00",
        "139000.00",
        "104000.00",
        "59000.00",
    ]
    # Total da competência: 174.000,00 (5 registros NORMAL).
    assert corpo["faixas"][0]["participacao_registros"] == pytest.approx(0.8, abs=1e-6)
    assert corpo["faixas"][0]["participacao_soma"] == pytest.approx(
        164000 / 174000, abs=1e-6
    )
    assert corpo["faixas"][-1]["participacao_soma"] == pytest.approx(
        59000 / 174000, abs=1e-6
    )

    assert corpo["por_tipo"] == [
        {
            "tipo_folha": "NORMAL",
            "registros": 4,
            "matriculas_distintas": 4,
            "soma_bruto": "164000.00",
        }
    ]
    _envelope(corpo)
    assert corpo["avisos"] == []


def test_supersalarios_recorrencia_agregada(cliente) -> None:
    corpo = cliente.get("/api/analytics/supersalarios?competencia=202601").json()
    recorrencia = corpo["recorrencia"]
    assert recorrencia["faixa_base"] == "20000.00"
    # Matrículas que ficaram >= 20.000 em alguma competência da série:
    # 1 competência: m3 (45.000); 2: m4 (59.000, 60.000) e m8 (50.000, 100.000);
    # 3: m1 (20.000, 25.000, 22.000) e m2 (35.000, 31.000, 32.000).
    assert recorrencia["distribuicao"] == [
        {"vezes": 1, "matriculas": 1},
        {"vezes": 2, "matriculas": 2},
        {"vezes": 3, "matriculas": 2},
    ]
    assert recorrencia["maximo"] == 3
    assert recorrencia["matriculas_acima_alguma_vez"] == 5
    # Nenhuma matrícula ou nome é exposto na recorrência.
    chaves = chaves_json(recorrencia)
    assert "matricula" not in chaves
    assert "nome" not in chaves


def test_supersalarios_faixas_customizadas_ordenadas(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/supersalarios?competencia=202601&faixas=50000,30000"
    ).json()
    assert [faixa["limite"] for faixa in corpo["faixas"]] == ["30000.00", "50000.00"]
    assert [faixa["registros"] for faixa in corpo["faixas"]] == [3, 1]
    assert corpo["recorrencia"]["faixa_base"] == "30000.00"
    # Acima de 30.000 em alguma competência: m2 (3), m3 (1), m4 (2), m8 (2).
    assert corpo["recorrencia"]["distribuicao"] == [
        {"vezes": 1, "matriculas": 1},
        {"vezes": 2, "matriculas": 2},
        {"vezes": 3, "matriculas": 1},
    ]


def test_supersalarios_respeita_conjunto_complementos(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/supersalarios?competencia=202601&conjunto=complementos@1"
    ).json()
    assert corpo["envelope"]["conjunto"] == {"id": "complementos", "versao": 1}
    assert [faixa["registros"] for faixa in corpo["faixas"]] == [1, 1, 0, 0]
    assert [faixa["soma_bruto"] for faixa in corpo["faixas"]] == [
        "30000.00",
        "30000.00",
        "0.00",
        "0.00",
    ]
    assert corpo["por_tipo"] == [
        {
            "tipo_folha": "PREVNORMAL",
            "registros": 1,
            "matriculas_distintas": 1,
            "soma_bruto": "30000.00",
        }
    ]
    assert corpo["recorrencia"]["distribuicao"] == [{"vezes": 1, "matriculas": 1}]


def test_supersalarios_agregada_nao_expoe_nome_nem_matricula(cliente) -> None:
    resposta = cliente.get("/api/analytics/supersalarios?competencia=202601")
    assert resposta.status_code == 200
    assert NOME_1 not in resposta.text
    assert NOME_2 not in resposta.text
    assert "00010001" not in resposta.text
    chaves = chaves_json(resposta.json())
    assert "nome" not in chaves
    assert "matricula" not in chaves
    assert "cpf" not in chaves


@pytest.mark.parametrize("faixas", ["abc", "0", "-100", "1.2.3", "20000,", ",20000"])
def test_supersalarios_faixas_invalidas(cliente, faixas) -> None:
    resposta = cliente.get(
        f"/api/analytics/supersalarios?competencia=202601&faixas={faixas}"
    )
    assert resposta.status_code == 422
    assert resposta.json()["campo"] == "faixas"


def test_supersalarios_limite_de_dez_faixas(cliente) -> None:
    faixas = ",".join(str(1000 * (i + 1)) for i in range(11))
    resposta = cliente.get(
        f"/api/analytics/supersalarios?competencia=202601&faixas={faixas}"
    )
    assert resposta.status_code == 422
    assert resposta.json()["campo"] == "faixas"


def test_supersalarios_competencia_e_conjunto_inexistentes(cliente) -> None:
    assert (
        cliente.get("/api/analytics/supersalarios?competencia=209912").status_code == 404
    )
    assert (
        cliente.get(
            "/api/analytics/supersalarios?competencia=202601&conjunto=foo"
        ).status_code
        == 404
    )


def test_supersalarios_conjunto_vazio_nao_quebra(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/supersalarios?competencia=202512&conjunto=complementos"
    ).json()
    assert all(faixa["registros"] == 0 for faixa in corpo["faixas"])
    assert all(faixa["soma_bruto"] == "0.00" for faixa in corpo["faixas"])
    assert corpo["por_tipo"] == []
    # A recorrência olha a série inteira do conjunto: em 202601 há um
    # PREVNORMAL de 30.000, então a distribuição não é vazia.
    assert corpo["recorrencia"]["distribuicao"] == [{"vezes": 1, "matriculas": 1}]
    assert corpo["recorrencia"]["maximo"] == 1
    assert "conjunto_sem_registros:complementos@1" in corpo["avisos"]
