"""Auditoria do ETL (Fase 8).

Lê o estado operacional gravado pelo próprio ETL — ``etl_runs`` e
``etl_competencia`` — e confere o ponteiro publicado em
``parquet/_meta/competencia/data.parquet``. Nada é recalculado e nada é
alterado: a auditoria mostra o que foi executado, quando, com qual versão e
qual foi o resultado por competência.

Banco ausente, tabelas ausentes ou ponteiro indisponível não derrubam a rota:
o serviço devolve listas vazias e um aviso técnico.
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

import duckdb

from riotransparencia.api.schemas_qualidade import (
    EtlAuditoriaResponse,
    EtlCompetenciaItem,
    EtlRunDetalheResponse,
    EtlRunItem,
    PublicacaoItem,
)
from riotransparencia.core.config import Settings

logger = logging.getLogger(__name__)

_SQL_RUNS = """
SELECT id, run_id, started_at, finished_at, status, etl_version,
       layout_version, staging_schema_version, conjuntos_version,
       competencias_total, competencias_ok, competencias_unchanged,
       competencias_falhas, duration_ms, error
  FROM etl_runs
 ORDER BY id DESC
 LIMIT ? OFFSET ?
"""

_SQL_RUN = """
SELECT id, run_id, started_at, finished_at, status, etl_version,
       layout_version, staging_schema_version, conjuntos_version,
       competencias_total, competencias_ok, competencias_unchanged,
       competencias_falhas, duration_ms, error
  FROM etl_runs
 WHERE run_id = ?
"""

_SQL_COMPETENCIAS = """
SELECT competencia, status, build_run_id, fingerprint, arquivo_sha256,
       rows, duplicate_groups, duplicate_extra_rows, keys_multiple,
       parquet_path, manifest_path, duration_ms, motivo_falha,
       created_at, updated_at
  FROM etl_competencia
 WHERE run_id = ?
 ORDER BY competencia
"""

_SQL_TOTAL = "SELECT count(*) AS total FROM etl_runs"


def _int(valor: Any) -> int | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _sha_curto(valor: str | None) -> str | None:
    return valor[:12] if isinstance(valor, str) and valor else None


class EtlAuditoriaService:
    """Consultas somente leitura sobre o registro operacional do ETL."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    # -- infraestrutura ---------------------------------------------------
    def _conectar(self) -> tuple[sqlite3.Connection | None, str | None]:
        db_path: Path = self._settings.db_path
        if not db_path.exists():
            return None, "banco_ausente"
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=5)
        except sqlite3.Error:
            return None, "banco_ilegivel"
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA query_only=ON")
        except sqlite3.Error:  # pragma: no cover - defensivo
            pass
        return conn, None

    @staticmethod
    def _run_item(linha: sqlite3.Row) -> EtlRunItem:
        return EtlRunItem(
            id=int(linha["id"]),
            run_id=str(linha["run_id"]),
            started_at=linha["started_at"],
            finished_at=linha["finished_at"],
            status=str(linha["status"]),
            etl_version=linha["etl_version"],
            layout_version=_int(linha["layout_version"]),
            staging_schema_version=_int(linha["staging_schema_version"]),
            conjuntos_version=linha["conjuntos_version"],
            competencias_total=_int(linha["competencias_total"]) or 0,
            competencias_ok=_int(linha["competencias_ok"]) or 0,
            competencias_unchanged=_int(linha["competencias_unchanged"]) or 0,
            competencias_falhas=_int(linha["competencias_falhas"]) or 0,
            duration_ms=_int(linha["duration_ms"]),
            error=linha["error"],
        )

    # -- listagem ---------------------------------------------------------
    def listar_runs(self, *, limit: int = 50, offset: int = 0) -> EtlAuditoriaResponse:
        conn, aviso = self._conectar()
        if conn is None:
            return EtlAuditoriaResponse(
                total=0, limit=limit, offset=offset, runs=[], avisos=[aviso or "banco_ilegivel"]
            )
        avisos: list[str] = []
        try:
            total_row = conn.execute(_SQL_TOTAL).fetchone()
            total = int(total_row["total"]) if total_row else 0
            linhas = conn.execute(_SQL_RUNS, (limit, offset)).fetchall()
        except sqlite3.Error as exc:
            logger.info("Auditoria ETL indisponível (%s).", type(exc).__name__)
            mensagem = str(exc).lower()
            return EtlAuditoriaResponse(
                total=0,
                limit=limit,
                offset=offset,
                runs=[],
                avisos=[
                    "banco_sem_tabelas"
                    if "no such table" in mensagem
                    else "etl_indisponivel"
                ],
            )
        finally:
            conn.close()
        return EtlAuditoriaResponse(
            total=total,
            limit=limit,
            offset=offset,
            runs=[self._run_item(linha) for linha in linhas],
            avisos=avisos,
        )

    # -- detalhe ----------------------------------------------------------
    def obter_run(self, run_id: str) -> EtlRunDetalheResponse | None:
        conn, _aviso = self._conectar()
        if conn is None:
            return None
        try:
            linha = conn.execute(_SQL_RUN, (run_id,)).fetchone()
            if linha is None:
                return None
            competencias = conn.execute(_SQL_COMPETENCIAS, (run_id,)).fetchall()
        except sqlite3.Error:
            logger.info("Detalhe de run ETL indisponível.")
            return None
        finally:
            conn.close()

        itens = [
            EtlCompetenciaItem(
                competencia=str(item["competencia"]),
                status=str(item["status"]),
                build_run_id=item["build_run_id"],
                fingerprint=item["fingerprint"],
                arquivo_sha256=item["arquivo_sha256"],
                rows=_int(item["rows"]),
                duplicate_groups=_int(item["duplicate_groups"]),
                duplicate_extra_rows=_int(item["duplicate_extra_rows"]),
                keys_multiple=_int(item["keys_multiple"]),
                parquet_path=item["parquet_path"],
                manifest_path=item["manifest_path"],
                duration_ms=_int(item["duration_ms"]),
                motivo_falha=item["motivo_falha"],
                created_at=item["created_at"],
                updated_at=item["updated_at"],
            )
            for item in competencias
        ]
        publicacao, avisos = self._publicacao()
        return EtlRunDetalheResponse(
            run=self._run_item(linha),
            competencias=itens,
            publicacao=publicacao,
            avisos=avisos,
        )

    # -- publicação -------------------------------------------------------
    def _publicacao(self) -> tuple[list[PublicacaoItem], list[str]]:
        ponteiro = self._settings.parquet_meta_dir / "competencia" / "data.parquet"
        if not ponteiro.exists():
            return [], ["ponteiro_publicado_ausente"]
        try:
            conexao = duckdb.connect(database=":memory:")
            try:
                linhas = conexao.execute(
                    f"SELECT competencia, etl_run_id, arquivo_sha256 "
                    f"FROM read_parquet('{ponteiro.as_posix()}') ORDER BY competencia"
                ).fetchall()
            finally:
                conexao.close()
        except Exception as exc:  # noqa: BLE001 — dependência opcional
            logger.info("Ponteiro publicado ilegível: %s", type(exc).__name__)
            return [], ["ponteiro_publicado_ilegivel"]

        itens: list[PublicacaoItem] = []
        avisos: list[str] = []
        conn, aviso = self._conectar()
        sqlite_por_competencia: dict[str, tuple[str | None, str | None]] = {}
        if conn is not None:
            try:
                registros = conn.execute(
                    """
                    SELECT c.competencia, c.build_run_id, c.arquivo_sha256
                      FROM etl_competencia AS c
                      JOIN etl_runs AS r ON r.run_id = c.run_id
                     WHERE c.competencia IN (
                           SELECT DISTINCT competencia FROM etl_competencia
                     )
                     ORDER BY c.updated_at DESC
                    """
                ).fetchall()
                for registro in registros:
                    competencia = str(registro["competencia"])
                    if competencia not in sqlite_por_competencia:
                        sqlite_por_competencia[competencia] = (
                            registro["build_run_id"],
                            registro["arquivo_sha256"],
                        )
            except sqlite3.Error:
                avisos.append("sqlite_etl_indisponivel")
            finally:
                conn.close()
        elif aviso:
            avisos.append(aviso)

        for competencia, run_id, sha256 in linhas:
            chave = str(int(competencia))
            sqlite_run, sqlite_sha = sqlite_por_competencia.get(chave, (None, None))
            consistente = None
            if sqlite_run is not None or sqlite_sha is not None:
                consistente = sqlite_run == run_id and sqlite_sha == sha256
            itens.append(
                PublicacaoItem(
                    competencia=chave,
                    publicado_run=run_id,
                    publicado_sha256=_sha_curto(sha256),
                    sqlite_run=sqlite_run,
                    sqlite_sha256=_sha_curto(sqlite_sha),
                    consistente=consistente,
                )
            )
        return itens, avisos


__all__ = ["EtlAuditoriaService"]
