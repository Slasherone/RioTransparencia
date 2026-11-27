"""API de investigações: CRUD, evidências, impacto e dossiê (Fase 7)."""

from __future__ import annotations

import sqlite3

BASE = {
    "titulo": "Investigação sintética",
    "assunto": "UA/A",
    "categoria": "remuneracao",
    "prioridade": "alta",
    "status": "nova",
    "observacoes": "observação inicial",
}


def _criar(cliente, **extra):
    payload = {**BASE, **extra}
    resposta = cliente.post("/api/investigacoes", json=payload)
    assert resposta.status_code == 201, resposta.text
    return resposta.json()


def _sha_atual(cliente, competencia: str) -> str:
    settings = cliente.app.state.settings
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT arquivo_sha256 FROM etl_competencia "
            "WHERE competencia = ? ORDER BY id DESC LIMIT 1",
            (competencia,),
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    return str(row["arquivo_sha256"])


def test_lista_inicial_vazia(cliente) -> None:
    corpo = cliente.get("/api/investigacoes").json()
    assert corpo["total"] == 0
    assert corpo["itens"] == []
    assert corpo["resumo"] == {"total": 0, "por_status": {}}
    assert corpo["avisos"] == ["nenhuma_investigacao"]


def test_criar_listar_e_detalhar(cliente) -> None:
    criada = _criar(cliente)
    assert criada["id"] == 1
    assert criada["status"] == "nova"
    assert criada["formatos_dossie"][:2] == ["html", "csv"]
    assert criada["evidencias"] == []
    assert criada["comentarios"] == []
    assert criada["documentos"] == []
    assert criada["historico"][0]["campo"] == "criacao"

    lista = cliente.get("/api/investigacoes").json()
    assert lista["total"] == 1
    assert lista["itens"][0]["titulo"] == BASE["titulo"]
    assert lista["itens"][0]["n_evidencias"] == 0
    assert lista["resumo"]["por_status"] == {"nova": 1}

    detalhe = cliente.get(f"/api/investigacoes/{criada['id']}").json()
    assert detalhe["observacoes"] == "observação inicial"
    assert detalhe["revalidacao_pendente"] is False


def test_atualizar_registra_historico(cliente) -> None:
    criada = _criar(cliente)
    resposta = cliente.patch(
        f"/api/investigacoes/{criada['id']}?autor=qa",
        json={"status": "em_analise", "conclusoes": "hipótese em avaliação"},
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["status"] == "em_analise"
    assert corpo["conclusoes"] == "hipótese em avaliação"
    campos = {item["campo"] for item in corpo["historico"]}
    assert {"criacao", "status", "conclusoes"} <= campos
    status_item = next(item for item in corpo["historico"] if item["campo"] == "status")
    assert status_item["valor_anterior"] == "nova"
    assert status_item["valor_novo"] == "em_analise"
    assert status_item["autor"] == "qa"


def test_filtros_e_paginacao(cliente) -> None:
    for indice in range(3):
        _criar(cliente, titulo=f"Investigação {indice}", prioridade="media")
    _criar(cliente, titulo="Outra", status="concluida", categoria="teto")

    assert cliente.get("/api/investigacoes?status=nova").json()["total"] == 3
    assert cliente.get("/api/investigacoes?prioridade=alta").json()["total"] == 1
    assert cliente.get("/api/investigacoes?categoria=teto").json()["total"] == 1
    assert cliente.get("/api/investigacoes?busca=Outra").json()["total"] == 1
    pagina = cliente.get("/api/investigacoes?limit=2&offset=0").json()
    assert pagina["total"] == 4
    assert len(pagina["itens"]) == 2


def test_comentario(cliente) -> None:
    criada = _criar(cliente)
    resposta = cliente.post(
        f"/api/investigacoes/{criada['id']}/comentarios",
        json={"texto": "comentário de teste", "autor": "qa"},
    )
    assert resposta.status_code == 201
    assert resposta.json()["texto"] == "comentário de teste"
    detalhe = cliente.get(f"/api/investigacoes/{criada['id']}").json()
    assert detalhe["comentarios"][0]["autor"] == "qa"
    assert any(item["campo"] == "comentario" for item in detalhe["historico"])


def test_evidencia_ok_alterada_e_revalidacao(cliente) -> None:
    criada = _criar(cliente)
    sha = _sha_atual(cliente, "202601")

    ok = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={
            "titulo": "Registro conferido",
            "competencia": "202601",
            "arquivo_sha256": sha,
            "source_line": 2,
            "criterio": "maior registro",
            "resultado": "conferido",
            "valor_observado": "25000,00",
            "base_versao": "folha_mensal@1",
        },
    )
    assert ok.status_code == 201
    assert ok.json()["status_revalidacao"] == "ok"
    assert ok.json()["valor_observado"] == "25000.00"

    alterada = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={
            "titulo": "Registro antigo",
            "competencia": "202601",
            "arquivo_sha256": "0" * 64,
            "source_line": 3,
        },
    )
    assert alterada.status_code == 201
    assert alterada.json()["status_revalidacao"] == "alterado"

    detalhe = cliente.get(f"/api/investigacoes/{criada['id']}").json()
    assert detalhe["revalidacao_pendente"] is True
    assert detalhe["n_evidencias_impactadas"] == 1
    assert "revalidacao_pendente" in detalhe["avisos"]
    assert [ev["status_revalidacao"] for ev in detalhe["evidencias"]] == ["ok", "alterado"]

    impacto = cliente.get("/api/investigacoes/impactos").json()
    assert impacto["total_investigacoes"] == 1
    assert impacto["total_evidencias"] == 1
    assert impacto["itens"][0]["evidencias"][0]["sha_atual"] == sha

    revalidada = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias/{alterada.json()['id']}/revalidar"
    )
    assert revalidada.status_code == 200
    assert revalidada.json()["status_revalidacao"] == "ok"
    assert revalidada.json()["revalidado_sha256"] == sha
    assert cliente.get("/api/investigacoes/impactos").json()["total_evidencias"] == 0


def test_evidencia_ausente_e_sem_referencia(cliente) -> None:
    criada = _criar(cliente)
    ausente = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={
            "titulo": "Competência sem build",
            "competencia": "202101",
            "arquivo_sha256": "1" * 64,
        },
    )
    assert ausente.status_code == 201
    assert ausente.json()["status_revalidacao"] == "ausente"

    sem_ref = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={"titulo": "Nota sem referência"},
    )
    assert sem_ref.status_code == 201
    assert sem_ref.json()["status_revalidacao"] == "sem_referencia"

    revalidar = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias/{ausente.json()['id']}/revalidar"
    )
    assert revalidar.status_code == 404
    assert revalidar.json()["campo"] == "competencia"


def test_documento_metadados_e_caminho_relativo(cliente) -> None:
    criada = _criar(cliente)
    ok = cliente.post(
        f"/api/investigacoes/{criada['id']}/documentos",
        json={
            "titulo": "Ofício",
            "caminho": "data/reports/oficio.pdf",
            "descricao": "resposta institucional",
        },
    )
    assert ok.status_code == 201
    assert ok.json()["caminho"] == "data/reports/oficio.pdf"

    invalido = cliente.post(
        f"/api/investigacoes/{criada['id']}/documentos",
        json={"titulo": "Fora", "caminho": "C:/Windows/segredo.txt"},
    )
    assert invalido.status_code == 422
    assert invalido.json()["campo"] == "caminho"

    bruto = cliente.post(
        f"/api/investigacoes/{criada['id']}/documentos",
        json={"titulo": "Bruto", "caminho": "data/raw/ArquivoTC202601.csv"},
    )
    assert bruto.status_code == 422
    assert bruto.json()["campo"] == "caminho"

    docs = cliente.post(
        f"/api/investigacoes/{criada['id']}/documentos",
        json={"titulo": "Doc", "caminho": "docs/nota.md"},
    )
    assert docs.status_code == 422
    assert docs.json()["campo"] == "caminho"

    traversal = cliente.post(
        f"/api/investigacoes/{criada['id']}/documentos",
        json={"titulo": "Traversal", "caminho": "data/reports/../raw/ArquivoTC202601.csv"},
    )
    assert traversal.status_code == 422
    assert traversal.json()["campo"] == "caminho"


def test_atualizacao_nula_e_rejeitada(cliente) -> None:
    criada = _criar(cliente)
    for campo in ("status", "assunto", "titulo", "categoria", "prioridade"):
        resposta = cliente.patch(
            f"/api/investigacoes/{criada['id']}", json={campo: None}
        )
        assert resposta.status_code == 422, campo
        assert resposta.json()["campo"] == campo


def test_sha_atual_competencia(cliente) -> None:
    sha = _sha_atual(cliente, "202601")
    ok = cliente.get("/api/investigacoes/sha-atual?competencia=202601")
    assert ok.status_code == 200
    assert ok.json()["disponivel"] is True
    assert ok.json()["sha_atual"] == sha
    assert ok.json()["build_run_id"]

    sem_build = cliente.get("/api/investigacoes/sha-atual?competencia=202101").json()
    assert sem_build["disponivel"] is False
    assert sem_build["aviso"] == "sem_build_publicado"
    assert cliente.get(
        "/api/investigacoes/sha-atual?competencia=202699"
    ).status_code == 422


def test_dossie_html_csv_e_pdf(cliente) -> None:
    criada = _criar(
        cliente,
        titulo="<script>alert(1)</script>",
        observacoes="linha 1\nlinha 2",
    )
    sha = _sha_atual(cliente, "202601")
    cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={
            "titulo": "Evidência <b>um</b>",
            "competencia": "202601",
            "arquivo_sha256": sha,
            "source_line": 2,
            "criterio": "teste",
            "resultado": "conferido",
            "base_versao": "folha_mensal@1",
            "etl_run_id": "run-sintetico",
        },
    )

    html = cliente.get(f"/api/investigacoes/{criada['id']}/dossie?formato=html")
    assert html.status_code == 200
    assert html.headers["content-type"].startswith("text/html")
    assert "attachment" in html.headers["content-disposition"]
    texto = html.text
    assert "Dossiê de investigação" in texto
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in texto
    assert "<script>alert(1)</script>" not in texto
    assert "não é conclusão jurídica" in texto
    assert "linha 1<br>linha 2" in texto
    assert sha in texto

    csv_resp = cliente.get(f"/api/investigacoes/{criada['id']}/dossie?formato=csv")
    assert csv_resp.status_code == 200
    assert csv_resp.headers["content-type"].startswith("text/csv")
    assert "investigacao,1" in csv_resp.text
    assert "evidencia" in csv_resp.text
    assert "folha_mensal@1" in csv_resp.text
    assert "run-sintetico" in csv_resp.text

    pdf = cliente.get(f"/api/investigacoes/{criada['id']}/dossie?formato=pdf")
    if pdf.status_code == 200:
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF")
    else:
        assert pdf.status_code == 503
        assert "exportacao_pdf_indisponivel" in pdf.json()["avisos"]

    xlsx = cliente.get(f"/api/investigacoes/{criada['id']}/dossie?formato=xlsx")
    if xlsx.status_code == 200:
        assert "spreadsheetml" in xlsx.headers["content-type"]
        assert xlsx.content.startswith(b"PK")
    else:
        assert xlsx.status_code == 503
        assert "exportacao_xlsx_indisponivel" in xlsx.json()["avisos"]


def test_validacoes(cliente) -> None:
    assert cliente.post("/api/investigacoes", json={}).status_code == 422
    assert (
        cliente.post("/api/investigacoes", json={**BASE, "status": "invalido"}).status_code
        == 422
    )
    assert (
        cliente.post("/api/investigacoes", json={**BASE, "prioridade": "urgente"}).status_code
        == 422
    )
    criada = _criar(cliente)
    assert (
        cliente.post(
            f"/api/investigacoes/{criada['id']}/evidencias",
            json={"titulo": "x", "source_line": 0},
        ).status_code
        == 422
    )
    assert (
        cliente.post(
            f"/api/investigacoes/{criada['id']}/evidencias",
            json={"titulo": "x", "arquivo_sha256": "abc"},
        ).status_code
        == 422
    )
    assert (
        cliente.post(
            f"/api/investigacoes/{criada['id']}/evidencias",
            json={"titulo": "x", "valor_observado": "abc"},
        ).status_code
        == 422
    )
    assert cliente.get("/api/investigacoes/999").status_code == 404
    assert cliente.get("/api/investigacoes?limit=0").status_code == 422


def test_persistencia_entre_aplicacoes(cliente) -> None:
    criada = _criar(cliente)
    settings = cliente.app.state.settings
    from fastapi.testclient import TestClient

    from riotransparencia.api.main import create_app

    outro = TestClient(create_app(settings))
    assert outro.get(f"/api/investigacoes/{criada['id']}").status_code == 200
    assert outro.get("/api/investigacoes").json()["total"] == 1


def test_banco_sem_tabelas_de_ingestao_nao_derruba(tmp_path) -> None:
    from fastapi.testclient import TestClient

    from riotransparencia.api.main import create_app
    from riotransparencia.core.config import Settings

    settings = Settings(data_dir=tmp_path / "sem_ingestao")
    client = TestClient(create_app(settings))
    criada = _criar(client)
    evidencia = client.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={
            "titulo": "Referência sem build",
            "competencia": "202601",
            "arquivo_sha256": "2" * 64,
        },
    )
    assert evidencia.status_code == 201
    assert evidencia.json()["status_revalidacao"] == "indisponivel"

    detalhe = client.get(f"/api/investigacoes/{criada['id']}")
    assert detalhe.status_code == 200
    assert "base_sem_tabelas" in detalhe.json()["avisos"]

    revalidar = client.post(
        f"/api/investigacoes/{criada['id']}/evidencias/{evidencia.json()['id']}/revalidar"
    )
    assert revalidar.status_code == 503
    assert "base_sem_tabelas" in revalidar.json()["avisos"]

    sha = client.get("/api/investigacoes/sha-atual?competencia=202601").json()
    assert sha["disponivel"] is False
    assert sha["aviso"] == "base_sem_tabelas"


def test_sha_em_maiusculas_e_normalizado(cliente) -> None:
    criada = _criar(cliente)
    sha = _sha_atual(cliente, "202601").upper()
    evidencia = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={
            "titulo": "SHA maiúsculo",
            "competencia": "202601",
            "arquivo_sha256": sha,
        },
    )
    assert evidencia.status_code == 201
    assert evidencia.json()["arquivo_sha256"] == sha.lower()
    assert evidencia.json()["status_revalidacao"] == "ok"


def test_revalidar_sem_sha_e_competencia_invalida(cliente) -> None:
    criada = _criar(cliente)
    sem_ref = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={"titulo": "Sem referência"},
    ).json()
    resposta = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias/{sem_ref['id']}/revalidar"
    )
    assert resposta.status_code == 422
    assert resposta.json()["campo"] == "competencia"

    invalida = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={"titulo": "Competência impossível", "competencia": "202699"},
    )
    assert invalida.status_code == 422
    assert invalida.json()["campo"] == "competencia"

    sem_sha = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias",
        json={"titulo": "Sem SHA", "competencia": "202601"},
    ).json()
    resposta = cliente.post(
        f"/api/investigacoes/{criada['id']}/evidencias/{sem_sha['id']}/revalidar"
    )
    assert resposta.status_code == 422
    assert resposta.json()["campo"] == "arquivo_sha256"


def test_dossie_404_e_impactos_vazio(cliente) -> None:
    assert cliente.get("/api/investigacoes/999/dossie").status_code == 404
    impactos = cliente.get("/api/investigacoes/impactos").json()
    assert impactos["total_investigacoes"] == 0
    assert impactos["total_evidencias"] == 0


def test_no_store_nas_rotas_de_investigacao(cliente) -> None:
    criada = _criar(cliente)
    urls = [
        "/api/investigacoes",
        f"/api/investigacoes/{criada['id']}",
        "/api/investigacoes/impactos",
        "/api/investigacoes/sha-atual?competencia=202601",
        f"/api/investigacoes/{criada['id']}/dossie?formato=html",
    ]
    for url in urls:
        resposta = cliente.get(url)
        assert resposta.status_code == 200, url
        assert resposta.headers.get("cache-control") == "no-store", url


def test_csv_neutraliza_formula(cliente) -> None:
    criada = _criar(cliente, titulo="=HYPERLINK(1)", observacoes="@cmd")
    cliente.post(
        f"/api/investigacoes/{criada['id']}/documentos",
        json={"titulo": "=DOC", "caminho": "data/reports/nota.txt"},
    )
    cliente.post(
        f"/api/investigacoes/{criada['id']}/comentarios",
        json={"texto": "+soma", "autor": "@autor"},
    )
    csv_resp = cliente.get(f"/api/investigacoes/{criada['id']}/dossie?formato=csv")
    assert csv_resp.status_code == 200
    assert "'=HYPERLINK(1)" in csv_resp.text
    assert "'@cmd" in csv_resp.text
    assert "'=DOC" in csv_resp.text
    assert "'@autor" in csv_resp.text
    assert "'+soma" in csv_resp.text

