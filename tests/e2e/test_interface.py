"""E2E da interface (Playwright): navegação, telas novas, filtros e exportação.

Requer `playwright` + Chromium instalados. A base é sintética; nenhum dado real
é usado.
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright")


def _ir(page, base: str, rota: str):
    page.goto(f"{base}/#/{rota}")
    page.wait_for_load_state("networkidle")


def test_navegacao_principal(page, endereco, sem_erros_js):
    page.goto(endereco)
    assert "Rio Transparência" in page.title()
    assert page.locator("#nav").count() == 1
    assert page.get_by_text("Panorama da base").count() >= 1
    assert page.locator("#filtro-competencia").count() == 1


def test_qualidade_com_indicadores(page, endereco, sem_erros_js):
    _ir(page, endereco, "qualidade")
    page.get_by_text("Indicadores de qualidade").wait_for(timeout=15000)
    page.get_by_text("Qualidade por coluna").wait_for(timeout=15000)
    assert page.locator("text=qualidade.integridade_arquivo").count() >= 1


def test_auditoria_etl(page, endereco, sem_erros_js):
    _ir(page, endereco, "etl")
    page.get_by_text("Runs do ETL").wait_for(timeout=15000)
    assert page.locator(".tabulator-row").count() >= 1


def test_dicionario(page, endereco, sem_erros_js):
    _ir(page, endereco, "dicionario")
    page.get_by_text("Campos", exact=True).first.wait_for(timeout=15000)
    assert page.get_by_text("MATRICULA").count() >= 1
    assert page.get_by_text("sensível", exact=False).count() >= 1


def test_linhagem(page, endereco, sem_erros_js):
    _ir(page, endereco, "linhagem")
    page.get_by_text("Linhagem dos dados").wait_for(timeout=15000)
    page.get_by_text("registro_operacional").wait_for(timeout=15000)


def test_registro_de_indicadores(page, endereco, sem_erros_js):
    _ir(page, endereco, "indicadores")
    page.get_by_text("Registro versionado").wait_for(timeout=15000)
    assert page.get_by_text("base.resumo").count() >= 1


def test_copilot_desligado(page, endereco, sem_erros_js):
    _ir(page, endereco, "copilot")
    page.get_by_text("Configuração local").wait_for(timeout=15000)
    assert page.get_by_text("desligado", exact=False).count() >= 1
    assert page.locator("input[name='base_url']").count() == 1


def test_exportacao_csv(page, endereco, sem_erros_js):
    _ir(page, endereco, "exportacoes")
    page.get_by_text("Nova exportação").wait_for(timeout=15000)
    page.select_option("select[name='indicador']", "base.resumo")
    page.select_option("select[name='formato']", "csv")
    page.fill("input[name='competencia']", "202601")
    with page.expect_download(timeout=30000) as download_info:
        page.click("[data-baixar]")
    download = download_info.value
    caminho = download.path()
    assert caminho is not None
    from pathlib import Path

    conteudo = Path(caminho).read_bytes().decode("utf-8")
    assert "# Resumo da folha" in conteudo
    assert "competencia;registros" in conteudo
    assert download.suggested_filename.endswith(".csv")
