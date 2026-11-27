"""``GET /api/analytics/perfil`` — histórico individual (porta detalhada)."""

from __future__ import annotations

import pytest


def _envelope(corpo: dict) -> None:
    envelope = corpo["envelope"]
    assert envelope["conjunto"] == {"id": "folha_mensal", "versao": 1}
    assert envelope["competencias"] == sorted(envelope["competencias"])
    assert envelope["etl_run_ids"]
    assert envelope["limitacoes"]
    assert any("PORTA DETALHADA" in texto for texto in envelope["limitacoes"])


def test_perfil_matricula_com_zero_a_esquerda(cliente) -> None:
    resposta = cliente.get("/api/analytics/perfil?matricula=00010001")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["matricula"] == "00010001"
    assert corpo["resumo"]["registros"] == 4
    assert corpo["resumo"]["competencias_presentes"] == 4
    assert corpo["resumo"]["primeira"] == "202512"
    assert corpo["resumo"]["ultima"] == "202603"
    assert corpo["resumo"]["bruto_total"] == "86000.00"
    assert corpo["resumo"]["liquido_total"] == "86000.00"
    assert corpo["resumo"]["media_bruta"] == "21500.00"
    assert corpo["resumo"]["mediana_bruta"] == "21000.00"
    assert corpo["resumo"]["maximo_bruto"] == "25000.00"
    _envelope(corpo)


def test_perfil_multiplos_vinculos_separados(cliente) -> None:
    corpo = cliente.get("/api/analytics/perfil?matricula=00010001").json()
    vinculos = {vinculo["sigla_ua"]: vinculo for vinculo in corpo["vinculos"]}
    assert set(vinculos) == {"UA/A", "UA/B"}
    assert vinculos["UA/A"] == {
        "sigla_ua": "UA/A",
        "primeira": "202512",
        "ultima": "202602",
        "competencias": 3,
        "tipos": ["NORMAL"],
    }
    assert vinculos["UA/B"] == {
        "sigla_ua": "UA/B",
        "primeira": "202603",
        "ultima": "202603",
        "competencias": 1,
        "tipos": ["NORMAL"],
    }
    assert "multiplos_vinculos:2" in corpo["avisos"]
    # Os vínculos não são consolidados: a série mantém a sigla de cada registro.
    assert [(item["competencia"], item["sigla_ua"]) for item in corpo["serie"]] == [
        ("202512", "UA/A"),
        ("202601", "UA/A"),
        ("202602", "UA/A"),
        ("202603", "UA/B"),
    ]
    assert all(item["registros_na_chave"] == 1 for item in corpo["serie"])


def test_perfil_posicao_por_registro(cliente) -> None:
    corpo = cliente.get("/api/analytics/perfil?matricula=00010001").json()
    # Última competência da matrícula: 202603. Registros: 19.000 (m1),
    # 32.000 (m2) e 60.000 (m4). A posição é por registro, não por pessoa.
    assert corpo["posicao"] == {
        "competencia": "202603",
        "posicao": 3,
        "total": 3,
        "valor": "19000.00",
    }


def test_perfil_janela_de_competencias(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/perfil?matricula=00010001&limite_competencias=2"
    ).json()
    assert corpo["resumo"]["registros"] == 2
    assert corpo["resumo"]["primeira"] == "202602"
    assert corpo["resumo"]["ultima"] == "202603"
    assert corpo["resumo"]["bruto_total"] == "41000.00"
    assert corpo["resumo"]["media_bruta"] == "20500.00"
    assert corpo["resumo"]["mediana_bruta"] == "20500.00"
    assert [item["competencia"] for item in corpo["serie"]] == ["202602", "202603"]
    assert "historico_limitado:2" in corpo["avisos"]
    assert corpo["posicao"]["competencia"] == "202603"


def test_perfil_preserva_multiplicidade_de_chave(cliente) -> None:
    corpo = cliente.get("/api/analytics/perfil?matricula=00010014").json()
    assert corpo["resumo"]["registros"] == 2
    assert corpo["resumo"]["competencias_presentes"] == 1
    assert corpo["resumo"]["bruto_total"] == "3000.00"
    assert corpo["resumo"]["media_bruta"] == "1500.00"
    assert corpo["resumo"]["mediana_bruta"] == "1500.00"
    assert corpo["resumo"]["maximo_bruto"] == "2000.00"
    # As duas linhas da mesma chave aparecem separadas, cada uma com
    # registros_na_chave=2 (nunca consolidadas).
    assert len(corpo["serie"]) == 2
    assert [item["valor_bruto"] for item in corpo["serie"]] == ["1000.00", "2000.00"]
    assert all(item["registros_na_chave"] == 2 for item in corpo["serie"])
    assert "registros_em_chave_multipla:2" in corpo["avisos"]
    # Posição por registro na única competência: 2.000 é o maior, posição 1 de 2.
    assert corpo["posicao"] == {
        "competencia": "202605",
        "posicao": 1,
        "total": 2,
        "valor": "2000.00",
    }


def test_perfil_404_quando_nao_existe(cliente) -> None:
    resposta = cliente.get("/api/analytics/perfil?matricula=00010099")
    assert resposta.status_code == 404
    corpo = resposta.json()
    assert corpo["tipo"] == "nao_encontrado"
    assert corpo["campo"] == "matricula"


def test_perfil_zero_a_esquerda_nao_e_convertido(cliente) -> None:
    # "10001" é outra matrícula (texto exato); não deve encontrar "00010001".
    resposta = cliente.get("/api/analytics/perfil?matricula=10001")
    assert resposta.status_code == 404


def test_perfil_e_porta_detalhada(cliente) -> None:
    resposta = cliente.get("/api/analytics/perfil?matricula=00010001")
    assert resposta.status_code == 200
    assert resposta.headers.get("cache-control") == "no-store"
    corpo = resposta.json()
    assert corpo["matricula"] == "00010001"
    assert corpo["serie"][0]["valor_bruto"] == "20000.00"
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/perfil?matricula=00010001&limite_competencias=0",
        "/api/analytics/perfil?matricula=00010001&limite_competencias=71",
        "/api/analytics/perfil?matricula=00010001%20",
        "/api/analytics/perfil?matricula=" + "9" * 33,
    ],
)
def test_perfil_parametros_invalidos(cliente, url) -> None:
    assert cliente.get(url).status_code == 422


def test_perfil_conjunto_inexistente(cliente) -> None:
    resposta = cliente.get("/api/analytics/perfil?matricula=00010001&conjunto=foo")
    assert resposta.status_code == 404
    assert resposta.json()["campo"] == "conjunto"
