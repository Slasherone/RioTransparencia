"""Testes do parser e da persistência do catálogo — HTML sintético, sem rede."""

import json

import pytest

from riotransparencia.ingest.catalog import (
    CATALOG_URL,
    CatalogEntry,
    CatalogParseError,
    build_catalog_payload,
    entries_from_payload,
    load_latest_catalog,
    parse_catalog_html,
    save_catalog,
    validate_competencia,
)

# HTML sintético imitando o padrão observado na fonte (âncoras com href para o
# repositório, atributo download/title e texto de exibição), com variações de
# robustez: URL relativa, atributos fora de ordem, marcação dentro do anchor,
# link duplicado, link não-CSV e competência inválida (mês 13).
HTML_SINTETICO = """
<html><body>
<p>Os arquivos abaixo estão no formato CSV.</p>
<a href="https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202111.csv"
   download="Salarios_Nov_21.csv" title="Salarios_Nov_21.csv"
   style="margin-right: 15px;">Salarios_Nov_21.csv</a>
<a title="Salarios_Dez_21.csv" href='//contrachequedoc.rio.gov.br/repositorio/ArquivoTC202112.csv'><span>Salarios_<b>Dez</b>_21.csv</span></a>
<a href="https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202201.csv">Salarios_Jan_22.csv</a>
<a href="https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202201.csv" download="outra.csv">outra.csv</a>
<a href="https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202213.csv">invalido.csv</a>
<a href="https://contrachequedoc.rio.gov.br/repositorio/nota.pdf">nota.pdf</a>
<a href="/contrachequeapi/transparencia">voltar</a>
</body></html>
"""


def test_parse_extrai_entradas_unicas_e_ordenadas():
    entries = parse_catalog_html(HTML_SINTETICO)
    assert [e.competencia for e in entries] == ["202111", "202112", "202201"]
    primeiro = entries[0]
    assert primeiro.url == "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202111.csv"
    assert primeiro.display_name == "Salarios_Nov_21.csv"
    assert primeiro.year == "2021" and primeiro.month == "11"


def test_parse_resolve_url_relativa_e_markup_interna():
    entries = {e.competencia: e for e in parse_catalog_html(HTML_SINTETICO)}
    assert entries["202112"].url == (
        "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202112.csv"
    )
    # texto interno com tags → nome de exibição sem marcação
    assert entries["202112"].display_name == "Salarios_Dez_21.csv"


def test_parse_ignora_invalidos_e_deduplica():
    entries = parse_catalog_html(HTML_SINTETICO)
    # mês 13 descartado; 202201 duplicado aparece uma única vez
    assert all(e.competencia != "202213" for e in entries)
    assert sum(1 for e in entries if e.competencia == "202201") == 1


def test_parse_sem_links_csv_leva_erro():
    with pytest.raises(CatalogParseError):
        parse_catalog_html("<html><body><a href='/outro'>x</a></body></html>")


def test_parse_rejeita_dominio_fora_da_lista_oficial():
    html = '<a href="https://evil.example.com/repositorio/ArquivoTC202111.csv">x.csv</a>'
    with pytest.raises(ValueError, match="não permitido"):
        parse_catalog_html(html)


def test_validate_competencia():
    assert validate_competencia("202111")
    assert validate_competencia("202601")
    assert not validate_competencia("202113")
    assert not validate_competencia("20210")
    assert not validate_competencia("")
    assert not validate_competencia("abcdef")


def test_payload_roundtrip_e_persistencia(tmp_path):
    entries = parse_catalog_html(HTML_SINTETICO)
    payload = build_catalog_payload(entries, source_url=CATALOG_URL)
    assert payload["entry_count"] == 3
    assert payload["competencia_min"] == "202111"
    assert payload["competencia_max"] == "202201"

    dated, latest = save_catalog(payload, tmp_path)
    assert dated.exists() and latest.name == "catalog_latest.json"
    with dated.open(encoding="utf-8") as fh:
        assert json.load(fh)["entry_count"] == 3

    loaded = load_latest_catalog(tmp_path)
    assert loaded == payload
    restored = entries_from_payload(loaded)
    assert restored == entries
    assert all(isinstance(e, CatalogEntry) for e in restored)


def test_load_latest_inexistente_retorna_none(tmp_path):
    assert load_latest_catalog(tmp_path) is None


def test_fetch_catalog_html_usa_sessao_fake():
    class FakeResponse:
        status_code = 200
        content = HTML_SINTETICO.encode("utf-8")
        encoding = "utf-8"

        def raise_for_status(self):
            return None

    class FakeSession:
        def __init__(self):
            self.calls = []

        def get(self, url, timeout=None):
            self.calls.append(url)
            return FakeResponse()

    from riotransparencia.ingest.catalog import fetch_catalog_html

    session = FakeSession()
    html = fetch_catalog_html(session, CATALOG_URL)
    assert session.calls == [CATALOG_URL]
    assert "ArquivoTC202111.csv" in html
