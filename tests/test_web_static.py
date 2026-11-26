"""Guardas do frontend estático: offline, servido pela API e sem recurso externo."""

from __future__ import annotations

import re
from pathlib import Path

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
