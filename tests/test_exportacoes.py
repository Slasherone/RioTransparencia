"""Fase 10 — exportações gerais agregadas (CSV/XLSX/PDF)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from analytics_fixtures import criar_base
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions

SENTINELA_NOME = "PESSOA_SINTETICA_01"
SENTINELA_MATRICULA = "00010001"


@pytest.fixture()
def cliente_export(tmp_path: Path):
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    client = TestClient(create_app(settings))
    try:
        yield client
    finally:
        reset_sessions()


def test_catalogo_de_exportacoes(cliente_export: TestClient):
    resposta = cliente_export.get("/api/exportacoes/indicadores")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["total"] == 12
    ids = {item["indicador"] for item in corpo["indicadores"]}
    assert "base.resumo" in ids
    assert "etl.runs" in ids
    assert "base.ranking" not in ids
    assert "base.perfil" not in ids


def test_exporta_csv_com_metadados(cliente_export: TestClient):
    resposta = cliente_export.post(
        "/api/exportacoes",
        json={
            "indicador": "base.resumo",
            "formato": "csv",
            "parametros": {"competencia": "202601", "conjunto": "folha_mensal@1"},
        },
    )
    assert resposta.status_code == 200
    assert "text/csv" in resposta.headers["content-type"]
    assert "attachment" in resposta.headers["content-disposition"]
    texto = resposta.content.decode("utf-8")
    assert "# Resumo da folha" in texto
    assert "# formula" in texto
    assert "# limitacao" in texto
    assert "competencia;registros" in texto
    assert SENTINELA_NOME not in texto
    assert SENTINELA_MATRICULA not in texto


def test_exporta_xlsx(cliente_export: TestClient):
    resposta = cliente_export.post(
        "/api/exportacoes",
        json={
            "indicador": "base.serie",
            "formato": "xlsx",
            "parametros": {
                "de": "202601",
                "ate": "202604",
                "metrica": "soma_bruto",
                "conjunto": "folha_mensal@1",
            },
        },
    )
    assert resposta.status_code == 200
    assert resposta.content[:2] == b"PK"
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(resposta.content), read_only=True)
    assert "Metadados" in wb.sheetnames
    assert any(nome.startswith("Série") for nome in wb.sheetnames)


def test_exporta_pdf(cliente_export: TestClient):
    resposta = cliente_export.post(
        "/api/exportacoes",
        json={
            "indicador": "base.teto",
            "formato": "pdf",
            "parametros": {"competencia": "202601", "conjunto": "folha_mensal@1"},
        },
    )
    assert resposta.status_code == 200
    assert resposta.headers["content-type"] == "application/pdf"
    assert resposta.content[:4] == b"%PDF"
    assert len(resposta.content) > 1000


def test_exporta_concentracao_com_filtro_de_area(cliente_export: TestClient):
    base = {
        "indicador": "base.concentracao",
        "formato": "csv",
        "parametros": {"competencia": "202601", "conjunto": "folha_mensal@1"},
    }
    sem_area = cliente_export.post("/api/exportacoes", json=base)
    assert sem_area.status_code == 200
    com_area = cliente_export.post(
        "/api/exportacoes",
        json={
            **base,
            "parametros": {
                "competencia": "202601",
                "conjunto": "folha_mensal@1",
                "area": "Saúde",
            },
        },
    )
    assert com_area.status_code == 200
    texto_sem = sem_area.content.decode("utf-8")
    texto_com = com_area.content.decode("utf-8")
    assert texto_com != texto_sem
    assert "Saúde" in texto_com
    assert "area;Saúde" in texto_com
    assert SENTINELA_NOME not in texto_com
    assert SENTINELA_MATRICULA not in texto_com


def test_rejeita_indicador_detalhado(cliente_export: TestClient):
    resposta = cliente_export.post(
        "/api/exportacoes",
        json={"indicador": "base.ranking", "formato": "csv", "parametros": {}},
    )
    assert resposta.status_code == 422
    assert "agregado" in resposta.json()["detalhe"].lower()


def test_rejeita_formato_invalido(cliente_export: TestClient):
    resposta = cliente_export.post(
        "/api/exportacoes",
        json={"indicador": "base.resumo", "formato": "docx", "parametros": {"competencia": "202601"}},
    )
    assert resposta.status_code == 422


def test_rejeita_parametro_obrigatorio_ausente(cliente_export: TestClient):
    resposta = cliente_export.post(
        "/api/exportacoes",
        json={"indicador": "base.resumo", "formato": "csv", "parametros": {}},
    )
    assert resposta.status_code == 422
    assert "competencia" in resposta.json()["detalhe"]
