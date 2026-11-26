"""Testes do registro operacional (SQLite) — idempotência e auditoria."""

import sqlite3

from riotransparencia.ingest import registry


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    registry.ensure_schema(conn)
    return conn


def test_ensure_schema_idempotente():
    conn = _conn()
    registry.ensure_schema(conn)
    registry.ensure_schema(conn)
    tables = {
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert {"files", "download_history"} <= tables


def test_upsert_file_idempotente_por_url():
    conn = _conn()
    url = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
    id1 = registry.upsert_file(conn, url=url, competencia="202301")
    id2 = registry.upsert_file(conn, url=url, competencia="202301")
    assert id1 == id2 > 0
    assert len(registry.list_files(conn)) == 1
    row = registry.get_file_by_url(conn, url)
    assert row["status"] == "pending"
    assert row["sha256"] is None


def test_upsert_atualiza_competencia_divergente():
    conn = _conn()
    url = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
    file_id = registry.upsert_file(conn, url=url, competencia="202301")
    registry.upsert_file(conn, url=url, competencia="202302")
    row = registry.get_file_by_id(conn, file_id)
    assert row["competencia"] == "202302"


def test_mark_file_collected_preserva_campos_com_coalesce():
    conn = _conn()
    url = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
    file_id = registry.upsert_file(conn, url=url, competencia="202301")
    registry.mark_file_collected(
        conn, file_id,
        status="downloaded", path="raw/2023/01/ArquivoTC202301.csv",
        sha256="a" * 64, size_bytes=100, collected_at="2026-01-01T00:00:00+00:00",
        etag='"e1"', last_modified="Mon, 01 Jan 2026 00:00:00 GMT",
    )
    # update parcial: só etag (demais campos preservados)
    registry.mark_file_collected(conn, file_id, status="unchanged", etag='"e2"')
    row = registry.get_file_by_id(conn, file_id)
    assert row["status"] == "unchanged"
    assert row["etag"] == '"e2"'
    assert row["sha256"] == "a" * 64
    assert row["size_bytes"] == 100
    assert row["path"] == "raw/2023/01/ArquivoTC202301.csv"
    assert row["collected_at"] == "2026-01-01T00:00:00+00:00"


def test_download_history_registra_tentativa():
    conn = _conn()
    url = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
    file_id = registry.upsert_file(conn, url=url, competencia="202301")
    history_id = registry.start_history(conn, file_id)
    registry.finish_history(conn, history_id, http_status=304, bytes_downloaded=0)

    history_id2 = registry.start_history(conn, file_id)
    registry.finish_history(conn, history_id2, http_status=200, bytes_downloaded=1234, error=None)

    rows = conn.execute(
        "SELECT * FROM download_history WHERE file_id = ? ORDER BY id", (file_id,)
    ).fetchall()
    assert len(rows) == 2
    assert rows[0]["http_status"] == 304 and rows[0]["bytes_downloaded"] == 0
    assert rows[1]["http_status"] == 200 and rows[1]["bytes_downloaded"] == 1234
    assert rows[0]["started_at"] and rows[0]["finished_at"]


def test_list_files_filtra_por_status():
    conn = _conn()
    base = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC{}.csv"
    id1 = registry.upsert_file(conn, url=base.format("202301"), competencia="202301")
    registry.upsert_file(conn, url=base.format("202302"), competencia="202302")
    registry.mark_file_collected(conn, id1, status="downloaded")
    baixados = registry.list_files(conn, statuses=("downloaded",))
    assert [row["competencia"] for row in baixados] == ["202301"]


def test_get_file_by_competencia():
    conn = _conn()
    url = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202301.csv"
    file_id = registry.upsert_file(conn, url=url, competencia="202301")
    row = registry.get_file_by_competencia(conn, "202301")
    assert row is not None and row["id"] == file_id
    assert registry.get_file_by_competencia(conn, "999999") is None
