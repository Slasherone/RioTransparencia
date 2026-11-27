"""Bootstrap do banco operacional SQLite.

Responsável apenas pela conexão e pelas tabelas-base. Módulos de domínio
(ex.: ``ingest.registry``, ``api.services.configuracoes``) criam suas próprias
tabelas de forma idempotente quando precisam.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from riotransparencia.core.config import Settings, get_settings
from riotransparencia.db.investigacoes_schema import _DDL as _INVESTIGACOES_DDL
from riotransparencia.db.monitoramento_schema import _DDL as _MONITORAMENTO_DDL

SCHEMA_VERSION = 4

CONFIGURACOES_DDL = """
    CREATE TABLE IF NOT EXISTS configuracoes (
        chave      TEXT PRIMARY KEY,
        valor      TEXT NOT NULL,
        versao     INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """

_BASE_DDL = [
    """
    CREATE TABLE IF NOT EXISTS schema_version (
        version    INTEGER NOT NULL,
        applied_at TEXT    NOT NULL
    )
    """,
    CONFIGURACOES_DDL,
    *_INVESTIGACOES_DDL,
    *_MONITORAMENTO_DDL,
]


def get_conn(settings: Settings | None = None) -> sqlite3.Connection:
    """Conexão nova com o banco operacional (linha como ``sqlite3.Row``).

    ``busy_timeout`` alto + WAL: coleta manual e tarefa agendada podem rodar ao
    mesmo tempo (ou duas execuções manuais) sem ``database is locked``. O
    ``settings`` permite isolar testes em diretório temporário.
    """
    settings = settings or get_settings()
    settings.ensure_dirs()
    conn = sqlite3.connect(settings.db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def bootstrap_database(settings: Settings | None = None) -> None:
    """Cria tabelas-base e registra a versão do schema (idempotente)."""
    conn = get_conn(settings)
    try:
        for ddl in _BASE_DDL:
            conn.execute(ddl)
        row = conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        atual = 0 if row is None or row["v"] is None else int(row["v"])
        if atual < SCHEMA_VERSION:
            conn.execute(
                "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
                (SCHEMA_VERSION, datetime.now(UTC).isoformat()),
            )
        conn.commit()
    finally:
        conn.close()
