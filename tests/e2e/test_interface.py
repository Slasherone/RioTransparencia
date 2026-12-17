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


def test_rota_inicial_rankings_e_grupos_colapsados(page, endereco, sem_erros_js):
    page.goto(endereco)
    page.wait_for_load_state("networkidle")
    page.get_by_text("Registros do ranking").wait_for(timeout=15000)
    assert page.locator("h1.page-title").inner_text() == "Rankings"
    assert page.locator("#nav-group-analise").is_visible()
    assert page.locator("#nav-group-individuo").is_visible()
    assert not page.locator("#nav-group-panorama").is_visible()


def test_sidebar_e_filtros_recolhem_e_grupos_expandem(page, endereco, sem_erros_js):
    _ir(page, endereco, "rankings")
    page.locator("#sidebar-toggle").click()
    assert "sidebar-collapsed" in (page.locator("body").get_attribute("class") or "")
    page.locator("#sidebar-toggle").click()
    assert "sidebar-collapsed" not in (page.locator("body").get_attribute("class") or "")

    page.locator("#filters-toggle").click()
    assert "is-collapsed" in (page.locator("#filterbar").get_attribute("class") or "")
    assert not page.locator("#filterbar-fields").is_visible()
    assert page.locator("#filters-compact").is_visible()
    page.locator("#filters-toggle").click()
    assert page.locator("#filterbar-fields").is_visible()

    toggle = page.locator('[data-group-toggle="panorama"]')
    toggle.click()
    assert page.locator("#nav-group-panorama").is_visible()
    toggle.click()
    assert not page.locator("#nav-group-panorama").is_visible()


def test_links_corrigidos_visao_geral_e_concentracao(page, endereco, sem_erros_js):
    _ir(page, endereco, "visao-geral")
    page.get_by_text("Atalhos", exact=True).wait_for(timeout=15000)
    page.locator(".shortcut", has_text="Competências").first.click()
    page.wait_for_function("location.hash.startsWith('#/competencias')", timeout=15000)

    _ir(page, endereco, "concentracao")
    page.locator(".page-actions a", has_text="Distribuição").click()
    page.wait_for_function("location.hash.startsWith('#/distribuicao')", timeout=15000)


def test_ranking_ordenacao_perfil_em_memoria_sem_matricula_na_url(page, endereco, sem_erros_js):
    page.goto(f"{endereco}/#/rankings?competencia=202601&conjunto=folha_mensal@1")
    page.wait_for_selector(".tabulator-row", timeout=15000)
    assert page.locator("#ranking-ordem option").count() >= 8
    valores_limite = page.locator("#ranking-limite option").evaluate_all("(els) => els.map((e) => e.value)")
    assert valores_limite == ["25", "50", "100", "200", "500"]
    page.select_option("#ranking-limite", "25")
    page.wait_for_selector(".tabulator-row", timeout=15000)
    prefs = page.evaluate("() => localStorage.getItem('rio:ui:v1') || ''")
    assert '"rankingPageSize":25' in prefs

    page.locator(".tabulator-row").first.click()
    page.wait_for_function("location.hash.startsWith('#/perfil')", timeout=15000)
    page.wait_for_selector("#perfil-matricula", timeout=15000)
    matricula = page.input_value("#perfil-matricula")
    assert matricula
    assert matricula not in page.url
    storage = page.evaluate(
        "() => [localStorage.getItem('rio:ui:v1') || '', sessionStorage.getItem('rio:filtros:v1') || '']"
    )
    assert all(matricula not in texto for texto in storage)
    page.get_by_text("Nome observado mais recente", exact=False).wait_for(timeout=15000)


def test_concentracao_detalhe_top1_e_perfil(page, endereco, sem_erros_js):
    page.goto(f"{endereco}/#/concentracao?competencia=202601&conjunto=folha_mensal@1")
    page.get_by_text("1% mais bem remunerado").first.wait_for(timeout=15000)
    page.locator('[data-recorte="top1"]').click()
    page.wait_for_selector(".concentracao-detalhe .tabulator-row", timeout=15000)
    assert "recorte=top1" in page.url
    assert "00010004" not in page.url
    page.locator(".concentracao-detalhe .tabulator-row").first.click()
    page.wait_for_function("location.hash.startsWith('#/perfil')", timeout=15000)
    page.wait_for_selector("#perfil-matricula", timeout=15000)
    matricula = page.input_value("#perfil-matricula")
    assert matricula
    assert matricula not in page.url


def test_supersalarios_detalhe_busca_no_corpo_e_perfil(page, endereco, sem_erros_js):
    page.goto(f"{endereco}/#/supersalarios?competencia=202601&conjunto=folha_mensal@1")
    page.locator("[data-faixa-detalhe]").first.wait_for(timeout=15000)
    page.locator("[data-faixa-detalhe]").first.click()
    page.wait_for_selector(".supersalarios-detalhe .tabulator-row", timeout=15000)
    busca = page.locator("[data-sup-busca-input]")
    busca.fill("SINTETICA_02")
    busca.press("Enter")
    page.get_by_text("PESSOA_SINTETICA_02").first.wait_for(timeout=15000)
    assert "SINTETICA" not in page.url
    storage = page.evaluate(
        "() => [localStorage.getItem('rio:ui:v1') || '', sessionStorage.getItem('rio:filtros:v1') || '']"
    )
    assert all("SINTETICA" not in texto for texto in storage)
    page.locator(".supersalarios-detalhe .tabulator-row").first.click()
    page.wait_for_function("location.hash.startsWith('#/perfil')", timeout=15000)
    page.wait_for_selector("#perfil-matricula", timeout=15000)
    assert page.input_value("#perfil-matricula") == "00010002"


def test_teclado_enter_abre_perfil_na_linha(page, endereco, sem_erros_js):
    page.goto(f"{endereco}/#/rankings?competencia=202601&conjunto=folha_mensal@1")
    page.wait_for_selector(".tabulator-row", timeout=15000)
    linha = page.locator(".tabulator-row").first
    linha.focus()
    linha.press("Enter")
    page.wait_for_function("location.hash.startsWith('#/perfil')", timeout=15000)
    page.wait_for_selector("#perfil-matricula", timeout=15000)
    assert page.input_value("#perfil-matricula")


def test_hubs_abas_preservam_rotas_e_navegam(page, endereco, sem_erros_js):
    _ir(page, endereco, "qualidade")
    page.locator(".hub-tabs").wait_for(timeout=15000)
    assert page.locator(".hub-tabs .hub-tab").count() == 4
    page.locator(".hub-tabs .hub-tab", has_text="Competências").click()
    page.wait_for_function("location.hash.startsWith('#/competencias')", timeout=15000)
    page.locator(".hub-tabs").wait_for(timeout=15000)
    # Rota antiga/individual continua abrindo o módulo diretamente.
    _ir(page, endereco, "investigacoes")
    page.get_by_text("Investigações").first.wait_for(timeout=15000)


def test_anomalias_detalhe_abre_perfil(page, endereco, sem_erros_js):
    page.goto(
        f"{endereco}/#/anomalias?competencia=202604&conjunto=folha_mensal@1&metodo=iqr&limiar=1.5"
    )
    page.locator("[data-carregar-detalhe]").wait_for(timeout=15000)
    page.locator("[data-carregar-detalhe]").click()
    page.wait_for_selector("[data-region='anomalias-detalhe'] .tabulator-row", timeout=15000)
    page.locator("[data-region='anomalias-detalhe'] .tabulator-row").first.click()
    page.wait_for_function("location.hash.startsWith('#/perfil')", timeout=15000)
    page.wait_for_selector("#perfil-matricula", timeout=15000)
    assert page.input_value("#perfil-matricula") == "00010008"
