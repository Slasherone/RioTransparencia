"""Testes do parser e da persistência do catálogo — HTML sintético, sem rede."""

import json

import pytest

from riotransparencia.ingest import catalog as catalog_mod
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

        def get(self, url, **kwargs):
            self.calls.append(url)
            return FakeResponse()

    from riotransparencia.ingest.catalog import fetch_catalog_html

    session = FakeSession()
    html = fetch_catalog_html(session, CATALOG_URL)
    assert session.calls == [CATALOG_URL]
    assert "ArquivoTC202111.csv" in html


# ---------------------------------------------------------------------------
# Backfill fora da janela publicada (sondagem HEAD; nenhum CSV é baixado)
# ---------------------------------------------------------------------------


class ProbeResponse:
    def __init__(self, status_code: int, headers: dict | None = None):
        self.status_code = status_code
        self.headers = dict(headers or {})
        self.closed = False

    def close(self):
        self.closed = True


class ProbeSession:
    """Sessão fake: status por competência; nada de corpo é transferido."""

    def __init__(self, statuses: dict[str, int], *, head_status: dict[str, int] | None = None):
        self.statuses = statuses
        self.head_status = dict(head_status or {})
        self.head_calls: list[dict] = []
        self.get_calls: list[dict] = []

    @staticmethod
    def _competencia(url: str) -> str:
        return url.rsplit("ArquivoTC", 1)[1][:6]

    def head(self, url, **kwargs):
        self.head_calls.append({"url": url, **kwargs})
        competencia = self._competencia(url)
        status = self.head_status.get(competencia, self.statuses.get(competencia, 404))
        headers = {}
        if status == 200:
            headers = {
                "Content-Length": "19370011",
                "ETag": '"abc"',
                "Last-Modified": "Fri, 20 Nov 2026 09:20:01 GMT",
            }
        return ProbeResponse(status, headers)

    def get(self, url, **kwargs):
        self.get_calls.append({"url": url, **kwargs})
        competencia = self._competencia(url)
        status = self.statuses.get(competencia, 404)
        headers = {"Content-Length": "1", "ETag": '"abc"'} if status in (200, 206) else {}
        if status == 206:
            headers["Content-Range"] = "bytes 0-0/19370011"
        return ProbeResponse(status, headers)


def test_direct_url_for_valida_competencia_e_dominio():
    url = catalog_mod.direct_url_for("202101")
    assert url == "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202101.csv"
    assert catalog_mod.assert_allowed_url(url) == url
    with pytest.raises(ValueError, match="Competência inválida"):
        catalog_mod.direct_url_for("202113")


def test_iter_competencias_atravessa_anos():
    assert catalog_mod.iter_competencias("202111", "202202") == [
        "202111", "202112", "202201", "202202",
    ]
    assert catalog_mod.iter_competencias("202610", "202610") == ["202610"]
    with pytest.raises(ValueError, match="invertido"):
        catalog_mod.iter_competencias("202201", "202112")


def test_probe_direct_presente_ausente_e_conclusivo():
    session = ProbeSession({"202101": 200, "202102": 404, "202103": 503})
    presente = catalog_mod.probe_direct(session, "202101", attempts=1)
    assert presente["outcome"] == "present"
    assert presente["content_length"] == 19370011
    assert presente["etag"] == '"abc"'

    ausente = catalog_mod.probe_direct(session, "202102", attempts=1)
    assert ausente["outcome"] == "absent"
    assert ausente["http_status"] == 404

    falhou = catalog_mod.probe_direct(session, "202103", attempts=1)
    assert falhou["outcome"] == "inconclusive"
    assert falhou["error"] and "503" in falhou["error"]


def test_probe_direct_head_nao_suportado_usa_get_um_byte():
    session = ProbeSession({"202104": 206}, head_status={"202104": 405})
    probe = catalog_mod.probe_direct(session, "202104", attempts=1)
    assert probe["outcome"] == "present"
    assert session.get_calls[0]["headers"] == {"Range": "bytes=0-0"}
    # tamanho real vem do total do Content-Range, não do corpo de 1 byte
    assert probe["content_length"] == 19370011


def test_run_backfill_grava_extra_sem_poluir_catalogo(tmp_path):
    session = ProbeSession({"202101": 200, "202102": 404, "202103": 200})
    payload, path = catalog_mod.run_backfill(
        session, tmp_path, "202101", "202103", attempts=1,
    )

    assert path == tmp_path / "catalog_extra.json"
    assert path.exists()
    assert payload["origin"] == "direct-probe"
    assert payload["probed_count"] == 3
    assert payload["present_count"] == 2
    assert payload["absent_count"] == 1
    assert payload["inconclusive_count"] == 0
    assert [e["competencia"] for e in payload["entries"]] == ["202101", "202103"]
    assert all(e["origin"] == "direct-probe" for e in payload["entries"])
    assert all(e["verified_at"] for e in payload["entries"])
    assert [a["competencia"] for a in payload["absent"]] == ["202102"]
    # snapshot oficial não é criado nem alterado
    assert not (tmp_path / "catalog_latest.json").exists()
    assert list(tmp_path.glob("catalog_2*.json")) == [] or all(
        p.name == "catalog_extra.json" for p in tmp_path.glob("catalog_*.json")
    )
    # nenhum CSV baixado: só HEAD
    assert len(session.head_calls) == 3
    assert session.get_calls == []


def test_run_backfill_preserva_competencias_fora_do_intervalo(tmp_path):
    anterior = {
        "origin": "direct-probe",
        "entries": [
            {"competencia": "202012", "url": catalog_mod.direct_url_for("202012"),
             "display_name": "ArquivoTC202012.csv", "origin": "direct-probe",
             "verified_at": "2026-11-01T00:00:00+00:00"},
        ],
        "absent": [],
        "inconclusive": [],
    }
    (tmp_path / "catalog_extra.json").write_text(
        json.dumps(anterior), encoding="utf-8",
    )

    session = ProbeSession({"202101": 200})
    payload, _ = catalog_mod.run_backfill(session, tmp_path, "202101", "202102", attempts=1)

    assert [e["competencia"] for e in payload["entries"]] == ["202012", "202101"]
    assert [a["competencia"] for a in payload["absent"]] == ["202102"]


def test_entries_from_extra_payload_tolera_campos_extras():
    payload = {
        "entries": [
            {
                "competencia": "202101",
                "url": catalog_mod.direct_url_for("202101"),
                "display_name": "ArquivoTC202101.csv",
                "origin": "direct-probe",
                "verified_at": "2026-11-26T00:00:00+00:00",
                "http_status": 200,
                "content_length": 100,
            },
        ],
    }
    entries = catalog_mod.entries_from_extra_payload(payload)
    assert entries == [
        CatalogEntry(
            url=catalog_mod.direct_url_for("202101"),
            competencia="202101",
            display_name="ArquivoTC202101.csv",
        ),
    ]


def test_merge_entries_oficial_prevalece():
    oficial = CatalogEntry(
        url=catalog_mod.direct_url_for("202111"),
        competencia="202111",
        display_name="Salarios_Nov_21.csv",
    )
    extra = [
        CatalogEntry(url=catalog_mod.direct_url_for("202111"), competencia="202111",
                     display_name="extra"),
        CatalogEntry(url=catalog_mod.direct_url_for("202101"), competencia="202101",
                     display_name="backfill"),
    ]
    merged, added = catalog_mod.merge_entries([oficial], extra)
    assert added == ["202101"]
    assert [e.competencia for e in merged] == ["202101", "202111"]
    assert merged[1].display_name == "Salarios_Nov_21.csv"


def test_entries_from_extra_ignora_dominio_fora_da_allowlist():
    payload = {
        "entries": [
            {"competencia": "202101", "url": "https://evil.example.com/ArquivoTC202101.csv",
             "display_name": "x.csv"},
            {"competencia": "202102", "url": catalog_mod.direct_url_for("202102"),
             "display_name": "ArquivoTC202102.csv"},
        ],
    }
    entries = catalog_mod.entries_from_extra_payload(payload)
    assert [e.competencia for e in entries] == ["202102"]


def test_load_extra_inexistente_retorna_none(tmp_path):
    assert catalog_mod.load_extra_catalog(tmp_path) is None


def test_backfill_preserva_entrada_confirmada_quando_probe_inconclusivo(tmp_path):
    """Item 7: 503 numa nova sondagem não apaga entrada já confirmada."""
    primeira = ProbeSession({"202101": 200})
    inicial, _ = catalog_mod.run_backfill(primeira, tmp_path, "202101", "202101", attempts=1)
    assert inicial["entries"][0]["content_length"] == 19370011

    ruim = ProbeSession({"202101": 503})
    payload, _ = catalog_mod.run_backfill(ruim, tmp_path, "202101", "202101", attempts=1)

    assert [e["competencia"] for e in payload["entries"]] == ["202101"]
    entrada = payload["entries"][0]
    assert entrada["inconclusive"] is True
    assert entrada["content_length"] == 19370011  # dado anterior preservado
    assert entrada["url"] == catalog_mod.direct_url_for("202101")
    assert entrada["http_status"] == 503
    assert payload["present_count"] == 0
    assert payload["preserved_count"] == 1
    assert payload["inconclusive"][0]["entry_preserved"] is True
    assert payload["absent_count"] == 0


def test_probe_direct_redirect_fora_da_allowlist_levanta():
    """Item 4: Location externo é recusado antes de nova conexão."""

    class RedirectSession:
        def head(self, url, **kwargs):
            return ProbeResponse(302, {"Location": "https://evil.example.com/x.csv"})

    with pytest.raises(ValueError, match="não permitido"):
        catalog_mod.probe_direct(RedirectSession(), "202101", attempts=1)


def test_fetch_catalog_falha_com_redirect_externo():
    class RedirectSession:
        def get(self, url, **kwargs):
            return ProbeResponse(302, {"Location": "https://evil.example.com/"})

    with pytest.raises(ValueError, match="não permitido"):
        catalog_mod.fetch_catalog_html(RedirectSession(), CATALOG_URL)
