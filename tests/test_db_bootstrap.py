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


def test_bootstrap_cria_tabelas_de_investigacao(tmp_path, monkeypatch):
    settings = Settings(data_dir=tmp_path / "data")
    monkeypatch.setattr(bs, "get_settings", lambda: settings)
    bs.bootstrap_database()
    conn = bs.get_conn()
    try:
        tabelas = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    finally:
        conn.close()
    assert {
        "investigacoes",
        "investigacao_evidencias",
        "investigacao_comentarios",
        "investigacao_documentos",
        "investigacao_historico",
        "favoritos",
        "regras_alerta",
        "regras_alerta_historico",
        "alertas",
    } <= tabelas
