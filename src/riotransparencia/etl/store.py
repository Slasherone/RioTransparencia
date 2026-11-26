"""Registro operacional do ETL no SQLite (``etl_runs`` / ``etl_competencia``).

O DDL é idempotente e vive neste módulo (mesmo padrão de ``ingest.registry``):
``db/bootstrap.py`` não é alterado. As tabelas guardam apenas estado de
execução, contagens e caminhos — nenhum valor de linha.

- ``etl_runs``: uma linha por **invocação** do CLI (``--run-id`` ou gerado).
- ``etl_competencia``: uma linha por competência processada em cada invocação,
  com ``status`` (``published``/``unchanged``/``failed``), fingerprint lógico,
  contagens e caminho do build.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

DDL_ETL_RUNS = """
CREATE TABLE IF NOT EXISTS etl_runs (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id                 TEXT    NOT NULL UNIQUE,
    started_at             TEXT    NOT NULL,
    finished_at            TEXT,
    status                 TEXT    NOT NULL,
    etl_version            TEXT    NOT NULL,
    layout_version         INTEGER NOT NULL,
    staging_schema_version INTEGER NOT NULL,
    conjuntos_version      TEXT    NOT NULL,
    competencias_total     INTEGER NOT NULL DEFAULT 0,
    competencias_ok        INTEGER NOT NULL DEFAULT 0,
    competencias_unchanged INTEGER NOT NULL DEFAULT 0,
    competencias_falhas    INTEGER NOT NULL DEFAULT 0,
    duration_ms            INTEGER,
    error                  TEXT
)
"""

DDL_ETL_COMPETENCIA = """
CREATE TABLE IF NOT EXISTS etl_competencia (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id           TEXT    NOT NULL REFERENCES etl_runs (run_id),
    competencia      TEXT    NOT NULL,
    status           TEXT    NOT NULL,
    build_run_id     TEXT,
    fingerprint      TEXT,
    arquivo_sha256   TEXT,
    rows             INTEGER,
    duplicate_groups INTEGER,
    duplicate_extra_rows INTEGER,
    keys_multiple    INTEGER,
    parquet_path     TEXT,
    manifest_path    TEXT,
    duration_ms      INTEGER,
    motivo_falha     TEXT,
    created_at       TEXT    NOT NULL,
    updated_at       TEXT    NOT NULL,
    UNIQUE (run_id, competencia)
)
"""

DDL_ETL_COMPETENCIA_IDX = """
CREATE INDEX IF NOT EXISTS idx_etl_competencia_comp
    ON etl_competencia (competencia, id DESC)
"""

_DDL = (DDL_ETL_RUNS, DDL_ETL_COMPETENCIA, DDL_ETL_COMPETENCIA_IDX)


def utcnow_iso() -> str:
    """Timestamp UTC ISO-8601 (segundos)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Cria tabelas/índices do ETL se não existirem (idempotente)."""
    for ddl in _DDL:
        conn.execute(ddl)
    conn.commit()


def start_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    etl_version: str,
    layout_version: int,
    staging_schema_version: int,
    conjuntos_version: str,
    total: int,
) -> None:
    """Abre a linha da invocação com ``status='running'``."""
    now = utcnow_iso()
    conn.execute(
        """
        INSERT INTO etl_runs (
            run_id, started_at, status, etl_version, layout_version,
            staging_schema_version, conjuntos_version, competencias_total
        ) VALUES (?, ?, 'running', ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            now,
            etl_version,
            layout_version,
            staging_schema_version,
            conjuntos_version,
            total,
        ),
    )
    conn.commit()


def finish_run(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    status: str,
    ok: int,
    unchanged: int,
    failed: int,
    duration_ms: int,
    error: str | None = None,
) -> None:
    """Fecha a invocação com o agregado final."""
    conn.execute(
        """
        UPDATE etl_runs
           SET finished_at = ?, status = ?, competencias_ok = ?,
               competencias_unchanged = ?, competencias_falhas = ?,
               duration_ms = ?, error = ?
         WHERE run_id = ?
        """,
        (utcnow_iso(), status, ok, unchanged, failed, duration_ms, error, run_id),
    )
    conn.commit()


def record_competencia(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    competencia: str,
    status: str,
    build_run_id: str | None = None,
    fingerprint: str | None = None,
    arquivo_sha256: str | None = None,
    rows: int | None = None,
    duplicate_groups: int | None = None,
    duplicate_extra_rows: int | None = None,
    keys_multiple: int | None = None,
    parquet_path: str | None = None,
    manifest_path: str | None = None,
    duration_ms: int | None = None,
    motivo_falha: str | None = None,
) -> None:
    """Upsert do resultado por competência (idempotente por ``run_id``)."""
    now = utcnow_iso()
    conn.execute(
        """
        INSERT INTO etl_competencia (
            run_id, competencia, status, build_run_id, fingerprint,
            arquivo_sha256, rows, duplicate_groups, duplicate_extra_rows,
            keys_multiple, parquet_path, manifest_path, duration_ms,
            motivo_falha, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (run_id, competencia) DO UPDATE SET
            status               = excluded.status,
            build_run_id         = excluded.build_run_id,
            fingerprint          = excluded.fingerprint,
            arquivo_sha256       = excluded.arquivo_sha256,
            rows                 = excluded.rows,
            duplicate_groups     = excluded.duplicate_groups,
            duplicate_extra_rows = excluded.duplicate_extra_rows,
            keys_multiple        = excluded.keys_multiple,
            parquet_path         = excluded.parquet_path,
            manifest_path        = excluded.manifest_path,
            duration_ms          = excluded.duration_ms,
            motivo_falha         = excluded.motivo_falha,
            updated_at           = excluded.updated_at
        """,
        (
            run_id,
            competencia,
            status,
            build_run_id,
            fingerprint,
            arquivo_sha256,
            rows,
            duplicate_groups,
            duplicate_extra_rows,
            keys_multiple,
            parquet_path,
            manifest_path,
            duration_ms,
            motivo_falha,
            now,
            now,
        ),
    )
    conn.commit()


def last_result_per_competencia(conn: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    """Última linha de ``etl_competencia`` por competência (maior ``id``)."""
    rows = conn.execute(
        """
        SELECT c.*
          FROM etl_competencia AS c
          JOIN (
                SELECT competencia, MAX(id) AS id
                  FROM etl_competencia
                 GROUP BY competencia
               ) AS latest
            ON latest.id = c.id
        """
    ).fetchall()
    return {str(row["competencia"]): row for row in rows}


def run_exists(conn: sqlite3.Connection, run_id: str) -> bool:
    row = conn.execute("SELECT 1 FROM etl_runs WHERE run_id = ?", (run_id,)).fetchone()
    return row is not None


__all__ = [
    "ensure_schema",
    "finish_run",
    "last_result_per_competencia",
    "record_competencia",
    "run_exists",
    "start_run",
    "utcnow_iso",
]
