"""Testes do bootstrap do banco operacional."""

import riotransparencia.db.bootstrap as bs
from riotransparencia.core.config import Settings


def test_bootstrap_idempotent(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path / "data")
    monkeypatch.setattr(bs, "get_settings", lambda: settings)

    bs.bootstrap_database()
    bs.bootstrap_database()  # segunda execução não deve duplicar a versão

    conn = bs.get_conn()
    try:
        rows = conn.execute("SELECT version FROM schema_version").fetchall()
    finally:
        conn.close()
    assert len(rows) == 1
    assert rows[0]["version"] == bs.SCHEMA_VERSION
