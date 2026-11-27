"""API de monitoramento, alertas e Central de Inteligência (Fase 7)."""

from __future__ import annotations

BASE = {"tipo": "matricula", "alvo": "00010001", "rotulo": "Favorito sintético"}


def test_fonte_e_institucional(cliente) -> None:
    fonte = cliente.get("/api/monitoramento/fonte")
    assert fonte.status_code == 200
    corpo = fonte.json()
    assert corpo["competencias_total"] == 6
    assert corpo["competencia_minima"] == "202512"
    assert corpo["competencia_maxima"] == "202605"
    assert corpo["meses_ausentes"] == []
    assert isinstance(corpo["qualidade"], list)

    inst = cliente.get("/api/monitoramento/institucional?competencia=202601")
    assert inst.status_code == 200
    dados = inst.json()
    assert dados["competencia"] == "202601"
    assert dados["competencia_anterior"] == "202512"
    assert dados["registros_atual"] == 5
    assert dados["registros_anterior"] == 1
    assert dados["soma_bruta_atual"] == "174000.00"
    assert dados["soma_bruta_anterior"] == "20000.00"
    assert any(item["orgao_id"] == "NAO-MAPEADO" for item in dados["itens"])


def test_institucional_erros(cliente) -> None:
    assert (
        cliente.get("/api/monitoramento/institucional?competencia=202699").status_code
        == 422
    )
    assert (
        cliente.get("/api/monitoramento/institucional?competencia=202101").status_code
        == 404
    )


def test_favoritos_crud_e_individual(cliente) -> None:
    vazio = cliente.get("/api/monitoramento/favoritos").json()
    assert vazio["total"] == 0
    assert vazio["avisos"] == ["nenhum_favorito"]

    criado = cliente.post("/api/monitoramento/favoritos", json=BASE)
    assert criado.status_code == 201
    favorito = criado.json()
    assert favorito["tipo"] == "matricula"
    assert favorito["alvo"] == "00010001"

    repetido = cliente.post("/api/monitoramento/favoritos", json=BASE)
    assert repetido.status_code == 201
    assert repetido.json()["id"] == favorito["id"]
    assert cliente.get("/api/monitoramento/favoritos").json()["total"] == 1

    individual = cliente.get("/api/monitoramento/individual")
    assert individual.status_code == 200
    item = individual.json()["itens"][0]
    assert item["competencia"] == "202603"
    assert item["disponivel"] is True
    assert item["registros"] == 1
    assert item["valor_bruto"] == "19000.00"

    orgao = cliente.post(
        "/api/monitoramento/favoritos",
        json={"tipo": "orgao", "alvo": "NAO-MAPEADO", "rotulo": "Não mapeado"},
    )
    assert orgao.status_code == 201
    individual = cliente.get("/api/monitoramento/individual").json()
    assert len(individual["itens"]) == 2

    removido = cliente.delete(f"/api/monitoramento/favoritos/{favorito['id']}")
    assert removido.status_code == 204
    assert cliente.get("/api/monitoramento/favoritos").json()["total"] == 1


def test_favorito_invalido(cliente) -> None:
    assert (
        cliente.post(
            "/api/monitoramento/favoritos",
            json={"tipo": "matricula", "alvo": "com espaço"},
        ).status_code
        == 422
    )
    assert (
        cliente.post(
            "/api/monitoramento/favoritos",
            json={"tipo": "orgao", "alvo": "x" * 65},
        ).status_code
        == 422
    )


def test_regras_e_avaliacao_de_alertas(cliente) -> None:
    regras = cliente.get("/api/monitoramento/regras").json()["itens"]
    assert {item["chave"] for item in regras} == {
        "variacao_orgao",
        "falha_coleta",
        "falha_etl",
        "qualidade_integridade",
    }
    assert all(item["ativo"] is True for item in regras)

    atualizada = cliente.put(
        "/api/monitoramento/regras/variacao_orgao",
        json={"parametros": {"limiar_pct": "1", "min_registros": 1}},
    )
    assert atualizada.status_code == 200
    assert atualizada.json()["versao"] == 2
    assert atualizada.json()["parametros"]["limiar_pct"] == "1"

    historico = cliente.get("/api/monitoramento/regras/variacao_orgao/historico")
    assert historico.status_code == 200
    assert historico.json()["itens"][0]["versao"] == 2
    assert historico.json()["itens"][0]["parametros"]["limiar_pct"] == "1"

    avaliacao = cliente.post("/api/monitoramento/alertas/avaliar?competencia=202601")
    assert avaliacao.status_code == 200
    assert avaliacao.json()["competencia"] == "202601"
    assert avaliacao.json()["gerados"] >= 1
    assert "variacao_orgao" in avaliacao.json()["regras_ativas"]

    alertas = cliente.get("/api/monitoramento/alertas").json()
    assert alertas["total"] >= 1
    alerta = alertas["itens"][0]
    assert alerta["regra_chave"] == "variacao_orgao"
    assert alerta["status"] == "novo"
    assert alerta["competencia"] == "202601"

    lido = cliente.patch(
        f"/api/monitoramento/alertas/{alerta['id']}", json={"status": "lido"}
    )
    assert lido.status_code == 200
    assert lido.json()["status"] == "lido"

    # Reavaliar não duplica o alerta já existente.
    cliente.post("/api/monitoramento/alertas/avaliar?competencia=202601")
    assert cliente.get("/api/monitoramento/alertas").json()["total"] == alertas["total"]


def test_regra_parametros_invalidos(cliente) -> None:
    assert (
        cliente.put(
            "/api/monitoramento/regras/variacao_orgao",
            json={"parametros": {"limiar_pct": "-1"}},
        ).status_code
        == 422
    )
    assert (
        cliente.put(
            "/api/monitoramento/regras/falha_coleta",
            json={"parametros": {"janela_dias": 0}},
        ).status_code
        == 422
    )
    assert (
        cliente.put(
            "/api/monitoramento/regras/falha_coleta",
            json={"parametros": {"desconhecido": 1}},
        ).status_code
        == 422
    )
    assert (
        cliente.put("/api/monitoramento/regras/inexistente", json={"ativo": False}).status_code
        == 404
    )


def test_alertas_filtros_e_erros(cliente) -> None:
    assert cliente.get("/api/monitoramento/alertas?status=foo").status_code == 422
    assert cliente.get("/api/monitoramento/alertas?limit=0").status_code == 422
    assert (
        cliente.patch("/api/monitoramento/alertas/999", json={"status": "lido"}).status_code
        == 404
    )


def test_central_com_achados(cliente) -> None:
    cliente.put(
        "/api/monitoramento/regras/variacao_orgao",
        json={"parametros": {"limiar_pct": "1", "min_registros": 1}},
    )
    resposta = cliente.get("/api/monitoramento/central?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["competencia"] == "202601"
    assert corpo["gerado_em"]
    assert corpo["achados"]
    tipos = {achado["tipo"] for achado in corpo["achados"]}
    assert "institucional" in tipos
    for achado in corpo["achados"]:
        assert achado["criterio"]
        assert achado["limitacoes"]
        assert achado["confianca"] in {"alta", "media", "baixa"}
        assert achado["acao"] == "criar_investigacao"


def test_no_store_no_monitoramento(cliente) -> None:
    for url in (
        "/api/monitoramento/fonte",
        "/api/monitoramento/institucional",
        "/api/monitoramento/favoritos",
        "/api/monitoramento/regras",
        "/api/monitoramento/alertas",
        "/api/monitoramento/central?competencia=202601",
    ):
        resposta = cliente.get(url)
        assert resposta.status_code == 200, url
        assert resposta.headers.get("cache-control") == "no-store", url
