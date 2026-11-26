"""Bootstrap do banco operacional SQLite.

Responsável apenas pela conexão e pelas tabelas-base. Módulos de domínio
(ex.: ``ingest.registry``) criam suas próprias tabelas de forma idempotente.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from riotransparencia.core.config import get_settings

SCHEMA_VERSION = 1

_BASE_DDL = [
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        version    INTEGER NOT NULL,
        applied_at TEXT    NOT NULL
    )
    """,
]


def get_conn() -> sqlite3.Connection:
    """Conexão nova com o banco operacional (linha como ``sqlite3.Row``).

    ``busy_timeout`` alto + WAL: coleta manual e tarefa agendada podem rodar ao
    mesmo tempo (ou duas execuções manuais) sem ``database is locked``.
    """
    settings = get_settings()
    settings.ensure_dirs()
    conn = sqlite3.connect(settings.db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def bootstrap_database() -> None:
    """Cria tabelas-base e registra a versão do schema (idempotente)."""
    conn = get_conn()
    try:
        for ddl in _BASE_DDL:
            conn.execute(ddl)
        row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        if row is None or row["v"] is None:
            conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (SCHEMA_VERSION, datetime.now(UTC).isoformat()),
            )
        conn.commit()
    finally:
        conn.close()
