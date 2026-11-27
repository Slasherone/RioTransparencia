"""``GET /api/analytics/timeline`` — eventos observacionais de uma matrícula."""

from __future__ import annotations

import pytest


def test_timeline_matricula_com_mudanca_de_unidade_e_variacoes(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/timeline?matricula=00010001&limiar_variacao=10"
    ).json()
    assert corpo["janela"] == {
        "primeira": "202512",
        "ultima": "202603",
        "competencias_observadas": 4,
        "meses_no_intervalo": 4,
        "meses_ausentes": 0,
        "limite_competencias": 70,
    }
    assert corpo["resumo"] == {
        "mudancas_unidade": 1,
        "mudancas_tipo_folha": 0,
        "lacunas": 0,
        "variacoes_acima_limiar": 3,
        "competencias_com_multiplos_vinculos": 0,
    }
    eventos = corpo["eventos"]
    assert eventos[0]["tipo"] == "primeira_observacao"
    assert eventos[0]["competencia"] == "202512"
    assert eventos[-1]["tipo"] == "ultima_observacao"
    mudanca = next(evento for evento in eventos if evento["tipo"] == "mudanca_unidade")
    assert mudanca["competencia"] == "202603"
    assert mudanca["unidades_anteriores"] == ["UA/A"]
    assert mudanca["unidades_atuais"] == ["UA/B"]
    variacoes = [evento for evento in eventos if evento["tipo"] == "variacao_remuneratoria"]
    assert [evento["competencia"] for evento in variacoes] == ["202601", "202602", "202603"]
    assert [evento["variacao_pct"] for evento in variacoes] == [25.0, -12.0, -13.64]
    assert "ausencia_de_registro_nao_confirma_desligamento" in corpo["avisos"]
    assert any(
        "não confirma desligamento" in texto
        for texto in corpo["envelope"]["limitacoes"]
    )


def test_timeline_limiar_padrao_nao_marca_variacoes_pequenas(cliente) -> None:
    corpo = cliente.get("/api/analytics/timeline?matricula=00010001").json()
    assert corpo["resumo"]["variacoes_acima_limiar"] == 0
    assert all(
        evento["tipo"] != "variacao_remuneratoria" for evento in corpo["eventos"]
    )


def test_timeline_lacuna_e_variacao_alta(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/timeline?matricula=00010008&limiar_variacao=50"
    ).json()
    assert corpo["janela"]["primeira"] == "202602"
    assert corpo["janela"]["ultima"] == "202604"
    assert corpo["janela"]["meses_no_intervalo"] == 3
    assert corpo["janela"]["meses_ausentes"] == 1
    assert corpo["resumo"]["lacunas"] == 1
    assert corpo["resumo"]["variacoes_acima_limiar"] == 1
    lacuna = next(evento for evento in corpo["eventos"] if evento["tipo"] == "lacuna")
    assert lacuna["competencia"] == "202603"
    assert lacuna["ausentes"] == ["202603"]
    variacao = next(
        evento for evento in corpo["eventos"] if evento["tipo"] == "variacao_remuneratoria"
    )
    assert variacao["competencia"] == "202604"
    assert variacao["variacao_pct"] == 100.0


def test_timeline_janela_limitada(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/timeline?matricula=00010001&limite_competencias=2"
    ).json()
    assert corpo["janela"]["primeira"] == "202602"
    assert corpo["janela"]["ultima"] == "202603"
    assert corpo["janela"]["limite_competencias"] == 2
    assert "historico_limitado:2" in corpo["avisos"]
    assert corpo["resumo"]["mudancas_unidade"] == 1


def test_timeline_limite_maior_que_historico_nao_avisa_truncagem(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/timeline?matricula=00010001&limite_competencias=10"
    ).json()
    assert corpo["janela"]["competencias_observadas"] == 4
    assert not any(aviso.startswith("historico_limitado") for aviso in corpo["avisos"])


def test_timeline_404_matricula_inexistente(cliente) -> None:
    resposta = cliente.get("/api/analytics/timeline?matricula=00019999")
    assert resposta.status_code == 404
    assert resposta.json()["campo"] == "matricula"


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/timeline?matricula=00010001&limite_competencias=0",
        "/api/analytics/timeline?matricula=00010001&limite_competencias=71",
        "/api/analytics/timeline?matricula=00010001&limiar_variacao=-1",
        "/api/analytics/timeline?matricula=00010001&limiar_variacao=1001",
        "/api/analytics/timeline?matricula=00010001%20",
        "/api/analytics/timeline?matricula=" + "9" * 33,
    ],
)
def test_timeline_parametros_invalidos(cliente, url) -> None:
    assert cliente.get(url).status_code == 422
