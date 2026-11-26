"""Registro operacional dos arquivos coletados e do histórico de downloads.

As tabelas vivem no SQLite operacional (``data/operacional.sqlite3``) obtido via
``riotransparencia.db.bootstrap.get_conn()``. O DDL é idempotente
(``CREATE TABLE IF NOT EXISTS``) e executado a partir deste módulo — o
``db/bootstrap.py`` não é alterado.

Tabelas:
- ``files``: estado atual de cada arquivo conhecido (por URL única).
- ``download_history``: uma linha por tentativa de coleta (inclusive checks
  que não baixaram nada), para auditoria.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime

logger = logging.getLogger(__name__)

DDL_FILES = """
CREATE TABLE IF NOT EXISTS files (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    url           TEXT    NOT NULL UNIQUE,
    competencia   TEXT    NOT NULL,
    path          TEXT,
    sha256        TEXT,
    size_bytes    INTEGER,
    collected_at  TEXT,
    etag          TEXT,
    last_modified TEXT,
    status        TEXT    NOT NULL DEFAULT 'pending',
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
)
"""

DDL_FILES_IDX = """
CREATE INDEX IF NOT EXISTS idx_files_competencia ON files (competencia)
"""

DDL_DOWNLOAD_HISTORY = """
CREATE TABLE IF NOT EXISTS download_history (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id          INTEGER NOT NULL REFERENCES files (id),
    started_at       TEXT    NOT NULL,
    finished_at      TEXT,
    http_status      INTEGER,
    bytes_downloaded INTEGER,
    attempts         INTEGER,
    bytes_partial    INTEGER,
    error            TEXT
)
"""

#: Colunas adicionadas depois da criação original (migração idempotente).
_DOWNLOAD_HISTORY_MIGRATIONS: tuple[tuple[str, str], ...] = (
    ("attempts", "ALTER TABLE download_history ADD COLUMN attempts INTEGER"),
    ("bytes_partial", "ALTER TABLE download_history ADD COLUMN bytes_partial INTEGER"),
)

DDL_HISTORY_IDX = """
CREATE INDEX IF NOT EXISTS idx_download_history_file ON download_history (file_id)
"""


def utcnow_iso() -> str:
    """Timestamp UTC ISO-8601 (segundos), usado em todos os registros."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    """Conexão com o banco operacional + schema da ingestão garantido."""
    from riotransparencia.db.bootstrap import get_conn

    conn = get_conn()
    ensure_schema(conn)
    return conn


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Cria as tabelas/índices da ingestão se não existirem (idempotente)."""
    for ddl in (DDL_FILES, DDL_FILES_IDX, DDL_DOWNLOAD_HISTORY, DDL_HISTORY_IDX):
        conn.execute(ddl)
    _migrate_download_history(conn)
    conn.commit()


def _migrate_download_history(conn: sqlite3.Connection) -> None:
    """Adiciona colunas novas em bancos criados por versões anteriores."""
    existing = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(download_history)").fetchall()
    }
    for column, ddl in _DOWNLOAD_HISTORY_MIGRATIONS:
        if column not in existing:
            conn.execute(ddl)
            logger.info("Migração: coluna download_history.%s adicionada.", column)


def upsert_file(conn: sqlite3.Connection, *, url: str, competencia: str) -> int:
    """Garante a linha em ``files`` para a URL (idempotente e à prova de corrida).

    Usa ``INSERT ... ON CONFLICT`` em vez de SELECT+INSERT: duas execuções
    simultâneas não geram ``UNIQUE constraint failed``. A competência só é
    reescrita se de fato mudou (a fonte pode renomear).
    """
    now = utcnow_iso()
    row = conn.execute(
        """
        INSERT INTO files (url, competencia, status, created_at, updated_at)
        VALUES (?, ?, 'pending', ?, ?)
        ON CONFLICT (url) DO UPDATE SET
            competencia = excluded.competencia,
            updated_at  = CASE
                              WHEN files.competencia <> excluded.competencia
                              THEN excluded.updated_at
                              ELSE files.updated_at
                          END
        RETURNING id
        """,
        (url, competencia, now, now),
    ).fetchone()
    conn.commit()
    return int(row["id"])


def get_file_by_url(conn: sqlite3.Connection, url: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM files WHERE url = ?", (url,)).fetchone()


def get_file_by_id(conn: sqlite3.Connection, file_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()


def get_file_by_competencia(conn: sqlite3.Connection, competencia: str) -> sqlite3.Row | None:
    """Arquivo registrado para a competência (mais recente por id, se vários)."""
    return conn.execute(
        "SELECT * FROM files WHERE competencia = ? ORDER BY id DESC LIMIT 1",
        (competencia,),
    ).fetchone()


def mark_file_collected(
    conn: sqlite3.Connection,
    file_id: int,
    *,
    status: str,
    path: str | None = None,
    sha256: str | None = None,
    size_bytes: int | None = None,
    collected_at: str | None = None,
    etag: str | None = None,
    last_modified: str | None = None,
) -> None:
    """Atualiza o estado do arquivo após uma coleta/check.

    Campos ``None`` preservam o valor anterior (COALESCE), exceto ``status``.
    """
    conn.execute(
        """
        UPDATE files
           SET status        = ?,
               path          = COALESCE(?, path),
               sha256        = COALESCE(?, sha256),
               size_bytes    = COALESCE(?, size_bytes),
               collected_at  = COALESCE(?, collected_at),
               etag          = COALESCE(?, etag),
               last_modified = COALESCE(?, last_modified),
               updated_at    = ?
         WHERE id = ?
        """,
        (status, path, sha256, size_bytes, collected_at, etag, last_modified, utcnow_iso(), file_id),
    )
    conn.commit()


def start_history(conn: sqlite3.Connection, file_id: int, started_at: str | None = None) -> int:
    """Abre uma linha de ``download_history``. Retorna o id."""
    cursor = conn.execute(
        "INSERT INTO download_history (file_id, started_at) VALUES (?, ?)",
        (file_id, started_at or utcnow_iso()),
    )
    conn.commit()
    return int(cursor.lastrowid or 0)


def finish_history(
    conn: sqlite3.Connection,
    history_id: int,
    *,
    finished_at: str | None = None,
    http_status: int | None = None,
    bytes_downloaded: int = 0,
    attempts: int | None = None,
    bytes_partial: int | None = None,
    error: str | None = None,
) -> None:
    """Fecha a linha de histórico com o resultado da tentativa."""
    conn.execute(
        """
        UPDATE download_history
           SET finished_at = ?, http_status = ?, bytes_downloaded = ?,
               attempts = COALESCE(?, attempts),
               bytes_partial = COALESCE(?, bytes_partial),
               error = ?
         WHERE id = ?
        """,
        (
            finished_at or utcnow_iso(), http_status, bytes_downloaded,
            attempts, bytes_partial, error, history_id,
        ),
    )
    conn.commit()


def list_files(conn: sqlite3.Connection, *, statuses: tuple[str, ...] | None = None) -> list[sqlite3.Row]:
    """Lista arquivos registrados (opcionalmente filtrados por status)."""
    if statuses:
        placeholders = ",".join("?" for _ in statuses)
        query = f"SELECT * FROM files WHERE status IN ({placeholders}) ORDER BY competencia"
        return conn.execute(query, statuses).fetchall()
    return conn.execute("SELECT * FROM files ORDER BY competencia").fetchall()


def _as_int(row: sqlite3.Row, key: str) -> int:
    return int(row[key])


def _as_str(row: sqlite3.Row, key: str) -> str | None:
    value = row[key]
    return None if value is None else str(value)


__all__ = [
    "connect",
    "ensure_schema",
    "finish_history",
    "get_file_by_competencia",
    "get_file_by_id",
    "get_file_by_url",
    "list_files",
    "mark_file_collected",
    "start_history",
    "upsert_file",
    "utcnow_iso",
]
