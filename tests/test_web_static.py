"""Guardas do frontend estático: offline, servido pela API e sem recurso externo."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app, web_dir

WEB = web_dir()
EXTERNO = re.compile(
    r"""(?:src|href)\s*=\s*["'](?:https?:)?//|url\(\s*["']?(?:https?:)?//""",
    re.IGNORECASE,
)


def _arquivos_web():
    if not WEB.is_dir():
        return []
    return [
        path
        for path in WEB.rglob("*")
        if path.is_file()
        and path.suffix.lower() in {".html", ".css", ".js"}
        and "vendor" not in path.parts
    ]


@pytest.mark.skipif(not WEB.is_dir(), reason="web/ ausente")
def test_frontend_nao_referencia_recursos_externos():
    """Nenhum src/href/url() pode apontar para fora de 127.0.0.1/localhost."""
    problemas = []
    for path in _arquivos_web():
        texto = path.read_text(encoding="utf-8", errors="replace")
        for match in EXTERNO.finditer(texto):
            trecho = match.group(0)
            if "127.0.0.1" in trecho or "localhost" in trecho:
                continue
            problemas.append(f"{path.relative_to(WEB)}: {trecho}")
    assert problemas == [], f"recursos externos: {problemas}"


@pytest.mark.skipif(not WEB.is_dir(), reason="web/ ausente")
def test_vendor_existe_e_e_referenciado():
    vendor = WEB / "vendor"
    for nome in ("echarts.min.js", "tabulator.min.js", "tabulator_midnight.min.css"):
        assert (vendor / nome).is_file(), f"vendor ausente: {nome}"
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert "vendor/echarts.min.js" in index
    assert "tabulator.min.js" in index


@pytest.mark.skipif(not (WEB / "index.html").is_file(), reason="index.html ausente")
def test_api_serve_frontend_sem_sombrear_api():
    client = TestClient(create_app())
    raiz = client.get("/")
    assert raiz.status_code == 200
    assert "text/html" in raiz.headers["content-type"]
    assert "Rio Transparência" in raiz.text

    assert client.get("/api/health").status_code == 200
    assert client.get("/vendor/echarts.min.js").status_code == 200
    assert client.get("/robots.txt").status_code == 200
    for caminho in (
        "/js/app.js",
        "/js/preferences.js",
        "/js/handoff.js",
        "/js/components/registros.js",
    ):
        assert client.get(caminho).status_code == 200, caminho


@pytest.mark.skipif(not WEB.is_dir(), reason="web/ ausente")
def test_links_das_views_nao_usam_data_nav_solto():
    """O handler global só intercepta data-nav com valor; links das views usam href."""
    problemas = []
    for path in (WEB / "js" / "views").glob("*.js"):
        texto = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"\bdata-nav\b", texto):
            problemas.append(path.name)
    for path in (WEB / "js" / "components").glob("*.js"):
        texto = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"\bdata-nav\b", texto):
            problemas.append(path.name)
    assert problemas == [], f"data-nav solto em views/components: {problemas}"


@pytest.mark.skipif(not WEB.is_dir(), reason="web/ ausente")
def test_tabelas_sem_altura_fixa_em_vh():
    """A página é o único scroll vertical; tabelas não podem fixar altura em vh."""
    problemas = []
    padrao = re.compile(r"height:\s*['\"]\d+vh['\"]")
    for pasta in (WEB / "js" / "views", WEB / "js" / "components"):
        for path in pasta.glob("*.js"):
            texto = path.read_text(encoding="utf-8", errors="replace")
            if padrao.search(texto):
                problemas.append(path.name)
    assert problemas == [], f"altura fixa em vh: {problemas}"


def test_rota_inicial_e_ranking():
    app_js = (WEB / "js" / "app.js").read_text(encoding="utf-8")
    assert "const DEFAULT_ROUTE = 'rankings';" in app_js
    assert "nav-group-toggle" in app_js
    assert "hub-tabs" in app_js
