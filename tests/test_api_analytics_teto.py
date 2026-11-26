"""``GET /api/analytics/teto`` — classificação indicativa por competência."""

from __future__ import annotations

from analytics_fixtures import NOME_1, chaves_json


def test_teto_2026_classificacao(cliente) -> None:
    resposta = cliente.get("/api/analytics/teto?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["competencia"] == "202601"
    assert corpo["base_utilizada"] == "valor_bruto"
    assert corpo["teto"] == {
        "valor": "37658.61",
        "vigencia_inicio": "2025-02-01",
        "vigencia_fim": None,
        "norma": "Lei 8.227/2023",
        "confianca": "media",
        "valor_presumido": True,
    }
    assert corpo["classificacao"] == {
        "total": 5,
        "acima_do_teto": 2,
        "com_desconto_excedente_teto": 2,
        "acima_e_com_desconto": 1,
        "dentro": 2,
    }
    assert corpo["por_tipo"] == [
        {
            "tipo_folha": "NORMAL",
            "registros": 5,
            "acima_do_teto": 2,
            "com_desconto_excedente_teto": 2,
            "dentro": 2,
        }
    ]
    assert "teto_presumido:sem_norma_localizada_para_2026" in corpo["avisos"]

    envelope = corpo["envelope"]
    assert envelope["conjunto"] == {"id": "folha_mensal", "versao": 1}
    assert envelope["competencias"] == ["202601"]
    assert envelope["filtros"]["teto_versao"] == 1
    assert envelope["filtros"]["teto_valor"] == "37658.61"
    assert any(
        "não se sabe quais parcelas" in texto.lower()
        or "NÃO se sabe quais parcelas" in texto
        for texto in envelope["limitacoes"]
    )
    assert any(
        "nunca uma conclusão jurídica" in texto.lower()
        or "nunca conclusão jurídica" in texto.lower()
        for texto in envelope["limitacoes"]
    )


def test_teto_2025_nao_presumido(cliente) -> None:
    corpo = cliente.get("/api/analytics/teto?competencia=202512").json()
    assert corpo["teto"]["valor"] == "37658.61"
    assert corpo["teto"]["valor_presumido"] is False
    assert corpo["teto"]["vigencia_inicio"] == "2025-02-01"
    assert corpo["classificacao"] == {
        "total": 1,
        "acima_do_teto": 0,
        "com_desconto_excedente_teto": 0,
        "acima_e_com_desconto": 0,
        "dentro": 1,
    }
    assert corpo["avisos"] == []


def test_teto_agregada_nao_expoe_nome_nem_matricula(cliente) -> None:
    resposta = cliente.get("/api/analytics/teto?competencia=202601")
    assert NOME_1 not in resposta.text
    assert "00010001" not in resposta.text
    chaves = chaves_json(resposta.json())
    assert "nome" not in chaves
    assert "matricula" not in chaves
    assert "cpf" not in chaves


def test_teto_competencia_e_conjunto_inexistentes(cliente) -> None:
    assert cliente.get("/api/analytics/teto?competencia=209912").status_code == 404
    assert (
        cliente.get("/api/analytics/teto?competencia=202601&conjunto=foo").status_code
        == 404
    )


def test_teto_conjunto_vazio_nao_quebra(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/teto?competencia=202512&conjunto=complementos"
    ).json()
    assert corpo["classificacao"] == {
        "total": 0,
        "acima_do_teto": 0,
        "com_desconto_excedente_teto": 0,
        "acima_e_com_desconto": 0,
        "dentro": 0,
    }
    assert corpo["por_tipo"] == []
    assert "conjunto_sem_registros:complementos@1" in corpo["avisos"]
