"""Leitura somente leitura do SQLite operacional.

Regras:
- a conexão é aberta com URI ``mode=ro`` e ``PRAGMA query_only=ON``;
- nenhum DDL, migração ou escrita é executado aqui;
- banco ausente, ilegível ou sem as tabelas da ingestão não derrubam a rota:
  o repositório devolve listas vazias e um aviso técnico.

A API nunca usa o SQLite como armazenamento analítico: as consultas abaixo
tocam apenas ``files`` e ``download_history`` (estado operacional da coleta).
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

#: Status de ``files`` que representam uma coleta concluída com sucesso.
STATUS_SUCESSO = ("downloaded", "unchanged")

_SQL_FILES = """
SELECT id, url, competencia, path, sha256, size_bytes, collected_at,
       etag, last_modified, status
  FROM files
 ORDER BY competencia, id
"""

_SQL_FILE_POR_COMPETENCIA = """
SELECT id, url, competencia, path, sha256, size_bytes, collected_at,
       etag, last_modified, status
  FROM files
 WHERE competencia = ?
 ORDER BY id DESC
 LIMIT 1
"""

_SQL_ATUALIZACOES = """
SELECT h.id, h.file_id, h.started_at, h.finished_at, h.http_status,
       h.bytes_downloaded, h.attempts, h.bytes_partial, h.error,
       f.competencia, f.status AS status_arquivo
  FROM download_history AS h
  LEFT JOIN files AS f ON f.id = h.file_id
 ORDER BY h.started_at DESC, h.id DESC
 LIMIT ? OFFSET ?
"""

_SQL_HISTORICO_RESUMO = """
SELECT COUNT(*)                                                          AS tentativas,
       COALESCE(SUM(CASE WHEN error IS NOT NULL THEN 1 ELSE 0 END), 0)   AS falhas,
       COALESCE(SUM(CASE WHEN error IS NULL
                          AND (http_status BETWEEN 200 AND 299 OR http_status = 304)
                         THEN 1 ELSE 0 END), 0)                          AS sucessos,
       COALESCE(SUM(COALESCE(bytes_downloaded, 0)), 0)                   AS bytes_baixados,
       MIN(started_at)                                                   AS primeira,
       MAX(started_at)                                                   AS ultima,
       MAX(CASE WHEN error IS NOT NULL THEN finished_at END)             AS ultima_falha
  FROM download_history
 WHERE file_id = ?
"""

_SQL_HISTORICO_STATUS = """
SELECT http_status, COUNT(*) AS n
  FROM download_history
 WHERE file_id = ? AND http_status IS NOT NULL
 GROUP BY http_status
 ORDER BY http_status
"""

_SQL_ESTATISTICAS = """
SELECT COUNT(*)                             AS arquivos,
       COUNT(DISTINCT competencia)          AS competencias,
       COALESCE(SUM(size_bytes), 0)         AS bytes
  FROM files
"""


def _int(valor: Any) -> int:
    return 0 if valor is None else int(valor)


class SqliteOperacional:
    """Consultas tipadas e somente leitura sobre o banco operacional."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    # -- infraestrutura ---------------------------------------------------
    def _conectar(self) -> tuple[sqlite3.Connection | None, str | None]:
        if not self._db_path.exists():
            return None, "banco_ausente"
        uri = f"file:{self._db_path.as_posix()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=5)
        except sqlite3.Error:
            logger.warning("SQLite operacional ilegível (abertura somente leitura).")
            return None, "banco_ilegivel"
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA query_only=ON")
        except sqlite3.Error:  # pragma: no cover - defensivo
            logger.warning("Não foi possível ativar query_only; seguindo em modo=ro.")
        return conn, None

    def _consultar(
        self, sql: str, params: tuple[Any, ...] = ()
    ) -> tuple[list[dict[str, Any]], str | None]:
        conn, aviso = self._conectar()
        if conn is None:
            return [], aviso
        try:
            linhas = conn.execute(sql, params).fetchall()
            return [dict(linha) for linha in linhas], None
        except sqlite3.Error as exc:
            logger.warning("Consulta operacional falhou (%s).", type(exc).__name__)
            mensagem = str(exc).lower()
            aviso = "banco_sem_tabelas" if "no such table" in mensagem else "banco_ilegivel"
            return [], aviso
        finally:
            conn.close()

    # -- files ------------------------------------------------------------
    def listar_files(self) -> tuple[list[dict[str, Any]], str | None]:
        """Todas as linhas de ``files`` (estado atual por URL)."""
        return self._consultar(_SQL_FILES)

    def obter_file(self, competencia: str) -> tuple[dict[str, Any] | None, str | None]:
        """Linha mais recente de ``files`` para a competência."""
        linhas, aviso = self._consultar(_SQL_FILE_POR_COMPETENCIA, (competencia,))
        return (linhas[0] if linhas else None), aviso

    # -- download_history -------------------------------------------------
    def contar_atualizacoes(self) -> tuple[int, str | None]:
        linhas, aviso = self._consultar("SELECT COUNT(*) AS total FROM download_history")
        if not linhas:
            return 0, aviso
        return _int(linhas[0].get("total")), aviso

    def listar_atualizacoes(
        self, *, limit: int, offset: int
    ) -> tuple[list[dict[str, Any]], str | None]:
        return self._consultar(_SQL_ATUALIZACOES, (limit, offset))

    def resumo_historico(self, file_id: int) -> tuple[dict[str, Any], str | None]:
        linhas, aviso = self._consultar(_SQL_HISTORICO_RESUMO, (file_id,))
        return (linhas[0] if linhas else {}), aviso

    def historico_por_status(self, file_id: int) -> tuple[dict[str, int], str | None]:
        linhas, aviso = self._consultar(_SQL_HISTORICO_STATUS, (file_id,))
        return {str(linha["http_status"]): _int(linha["n"]) for linha in linhas}, aviso

    # -- agregados --------------------------------------------------------
    def estatisticas(self) -> tuple[dict[str, int], str | None]:
        linhas, aviso = self._consultar(_SQL_ESTATISTICAS)
        if not linhas:
            return {"arquivos": 0, "competencias": 0, "bytes": 0}, aviso
        linha = linhas[0]
        return {
            "arquivos": _int(linha.get("arquivos")),
            "competencias": _int(linha.get("competencias")),
            "bytes": _int(linha.get("bytes")),
        }, aviso

    def ultima_coleta_historico(self) -> tuple[str | None, str | None]:
        """Última tentativa concluída com sucesso em ``download_history``."""
        linhas, aviso = self._consultar(
            """
            SELECT MAX(finished_at) AS ultima
              FROM download_history
             WHERE error IS NULL
               AND (http_status BETWEEN 200 AND 299 OR http_status = 304)
            """
        )
        if not linhas:
            return None, aviso
        return linhas[0].get("ultima"), aviso
