"""Persistência SQLite do módulo de investigações (Fase 7).

Somente dados operacionais e referências; nenhum registro da folha é copiado.
Toda escrita é transacional e registra histórico quando altera um campo
relevante. As funções devolvem ``sqlite3.Row`` e não conhecem Pydantic.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from typing import Any

from riotransparencia.core.config import Settings
from riotransparencia.db.bootstrap import get_conn
from riotransparencia.db.investigacoes_schema import _DDL

CAMPOS_ATUALIZAVEIS = (
    "titulo",
    "assunto",
    "categoria",
    "prioridade",
    "status",
    "responsavel",
    "observacoes",
    "conclusoes",
)


def _agora() -> str:
    return datetime.now(UTC).isoformat()


class InvestigacoesRepository:
    """Acesso ao SQLite operacional para investigações e anexos."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._schema_ok = False

    def _conn(self) -> sqlite3.Connection:
        conn = get_conn(self._settings)
        if not self._schema_ok:
            try:
                for ddl in _DDL:
                    conn.execute(ddl)
                conn.commit()
                self._schema_ok = True
            except Exception:
                conn.close()
                raise
        return conn

    @staticmethod
    def _historico(
        conn: sqlite3.Connection,
        investigacao_id: int,
        campo: str,
        anterior: Any,
        novo: Any,
        autor: str | None = None,
        detalhe: str | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO investigacao_historico
                (investigacao_id, campo, valor_anterior, valor_novo, autor, detalhe, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                investigacao_id,
                campo,
                None if anterior is None else str(anterior),
                None if novo is None else str(novo),
                autor,
                detalhe,
                _agora(),
            ),
        )

    def criar(self, dados: dict[str, Any]) -> int:
        agora = _agora()
        arquivada_em = agora if dados["status"] == "arquivada" else None
        conn = self._conn()
        try:
            cursor = conn.execute(
                """
                INSERT INTO investigacoes
                    (titulo, assunto, categoria, prioridade, status, responsavel,
                     observacoes, conclusoes, created_at, updated_at, archived_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dados["titulo"],
                    dados.get("assunto", ""),
                    dados["categoria"],
                    dados["prioridade"],
                    dados["status"],
                    dados.get("responsavel"),
                    dados.get("observacoes"),
                    dados.get("conclusoes"),
                    agora,
                    agora,
                    arquivada_em,
                ),
            )
            investigacao_id = int(cursor.lastrowid)
            self._historico(conn, investigacao_id, "criacao", None, dados["titulo"])
            conn.commit()
            return investigacao_id
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def listar(
        self,
        *,
        status: str | None = None,
        prioridade: str | None = None,
        categoria: str | None = None,
        busca: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[sqlite3.Row], int, dict[str, int]]:
        condicoes: list[str] = []
        parametros: list[Any] = []
        if status:
            condicoes.append("status = ?")
            parametros.append(status)
        if prioridade:
            condicoes.append("prioridade = ?")
            parametros.append(prioridade)
        if categoria:
            condicoes.append("categoria = ?")
            parametros.append(categoria)
        if busca:
            condicoes.append(
                "(titulo LIKE ? ESCAPE '\\' OR assunto LIKE ? ESCAPE '\\' "
                "OR responsavel LIKE ? ESCAPE '\\')"
            )
            escapada = (
                busca.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            )
            alvo = f"%{escapada}%"
            parametros.extend([alvo, alvo, alvo])
        where = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
        conn = self._conn()
        try:
            total = int(
                conn.execute(
                    f"SELECT count(*) FROM investigacoes {where}", parametros
                ).fetchone()[0]
            )
            rows = conn.execute(
                f"""
                SELECT * FROM investigacoes {where}
                 ORDER BY
                   CASE status
                     WHEN 'nova' THEN 0
                     WHEN 'em_analise' THEN 1
                     WHEN 'aguardando_documentacao' THEN 2
                     WHEN 'aguardando_validacao' THEN 3
                     WHEN 'concluida' THEN 4
                     ELSE 5
                   END,
                   updated_at DESC, id DESC
                 LIMIT ? OFFSET ?
                """,
                [*parametros, limit, offset],
            ).fetchall()
            por_status = {
                str(row["status"]): int(row["n"])
                for row in conn.execute(
                    "SELECT status, count(*) AS n FROM investigacoes GROUP BY status"
                )
            }
            return list(rows), total, por_status
        finally:
            conn.close()

    def obter(self, investigacao_id: int) -> sqlite3.Row | None:
        conn = self._conn()
        try:
            return conn.execute(
                "SELECT * FROM investigacoes WHERE id = ?", (investigacao_id,)
            ).fetchone()
        finally:
            conn.close()

    def atualizar(
        self,
        investigacao_id: int,
        campos: dict[str, Any],
        *,
        autor: str | None = None,
    ) -> bool:
        if not campos:
            return False
        invalidos = set(campos) - set(CAMPOS_ATUALIZAVEIS)
        if invalidos:
            raise ValueError(f"campos não atualizáveis: {sorted(invalidos)}")
        conn = self._conn()
        try:
            atual = conn.execute(
                "SELECT * FROM investigacoes WHERE id = ?", (investigacao_id,)
            ).fetchone()
            if atual is None:
                return False
            sets = ", ".join(f"{campo} = ?" for campo in campos)
            valores = list(campos.values())
            agora = _agora()
            conn.execute(
                f"UPDATE investigacoes SET {sets}, updated_at = ? WHERE id = ?",
                [*valores, agora, investigacao_id],
            )
            for campo, novo in campos.items():
                anterior = atual[campo]
                if anterior != novo:
                    self._historico(
                        conn, investigacao_id, campo, anterior, novo, autor
                    )
            if campos.get("status") == "arquivada" and atual["archived_at"] is None:
                conn.execute(
                    "UPDATE investigacoes SET archived_at = ? WHERE id = ?",
                    (agora, investigacao_id),
                )
            if campos.get("status") and campos["status"] != "arquivada":
                conn.execute(
                    "UPDATE investigacoes SET archived_at = NULL WHERE id = ?",
                    (investigacao_id,),
                )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------- comentários
    def adicionar_comentario(
        self, investigacao_id: int, texto: str, autor: str | None
    ) -> int:
        conn = self._conn()
        try:
            if conn.execute(
                "SELECT 1 FROM investigacoes WHERE id = ?", (investigacao_id,)
            ).fetchone() is None:
                raise LookupError("investigação não encontrada")
            cursor = conn.execute(
                """
                INSERT INTO investigacao_comentarios (investigacao_id, autor, texto, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (investigacao_id, autor, texto, _agora()),
            )
            self._historico(
                conn, investigacao_id, "comentario", None, texto[:120], autor
            )
            conn.execute(
                "UPDATE investigacoes SET updated_at = ? WHERE id = ?",
                (_agora(), investigacao_id),
            )
            conn.commit()
            return int(cursor.lastrowid)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def comentarios(self, investigacao_id: int) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(
                conn.execute(
                    "SELECT * FROM investigacao_comentarios "
                    "WHERE investigacao_id = ? ORDER BY created_at, id",
                    (investigacao_id,),
                )
            )
        finally:
            conn.close()

    # --------------------------------------------------------------- evidências
    def adicionar_evidencia(
        self, investigacao_id: int, dados: dict[str, Any], autor: str | None
    ) -> int:
        conn = self._conn()
        try:
            if conn.execute(
                "SELECT 1 FROM investigacoes WHERE id = ?", (investigacao_id,)
            ).fetchone() is None:
                raise LookupError("investigação não encontrada")
            agora = _agora()
            cursor = conn.execute(
                """
                INSERT INTO investigacao_evidencias
                    (investigacao_id, titulo, competencia, arquivo_sha256, source_line,
                     etl_run_id, criterio, resultado, valor_observado, coletado_em,
                     base_versao, revalidado_em, revalidado_sha256, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    investigacao_id,
                    dados["titulo"],
                    dados.get("competencia"),
                    dados.get("arquivo_sha256"),
                    dados.get("source_line"),
                    dados.get("etl_run_id"),
                    dados.get("criterio"),
                    dados.get("resultado"),
                    dados.get("valor_observado"),
                    dados.get("coletado_em"),
                    dados.get("base_versao"),
                    agora if dados.get("arquivo_sha256") else None,
                    dados.get("arquivo_sha256"),
                    agora,
                ),
            )
            self._historico(
                conn,
                investigacao_id,
                "evidencia",
                None,
                dados["titulo"],
                autor,
                detalhe=dados.get("competencia"),
            )
            conn.execute(
                "UPDATE investigacoes SET updated_at = ? WHERE id = ?",
                (agora, investigacao_id),
            )
            conn.commit()
            return int(cursor.lastrowid)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def evidencias(self, investigacao_id: int) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(
                conn.execute(
                    "SELECT * FROM investigacao_evidencias "
                    "WHERE investigacao_id = ? ORDER BY created_at, id",
                    (investigacao_id,),
                )
            )
        finally:
            conn.close()

    def evidencias_para(self, ids: list[int]) -> dict[int, list[sqlite3.Row]]:
        if not ids:
            return {}
        marcadores = ", ".join("?" for _ in ids)
        conn = self._conn()
        try:
            rows = conn.execute(
                f"SELECT * FROM investigacao_evidencias "
                f"WHERE investigacao_id IN ({marcadores}) ORDER BY investigacao_id, id",
                ids,
            )
            resultado: dict[int, list[sqlite3.Row]] = {i: [] for i in ids}
            for row in rows:
                resultado.setdefault(int(row["investigacao_id"]), []).append(row)
            return resultado
        finally:
            conn.close()

    def obter_evidencia(
        self, investigacao_id: int, evidencia_id: int
    ) -> sqlite3.Row | None:
        conn = self._conn()
        try:
            return conn.execute(
                "SELECT * FROM investigacao_evidencias "
                "WHERE id = ? AND investigacao_id = ?",
                (evidencia_id, investigacao_id),
            ).fetchone()
        finally:
            conn.close()

    def revalidar_evidencia(
        self,
        investigacao_id: int,
        evidencia_id: int,
        *,
        sha_atual: str,
        autor: str | None,
    ) -> None:
        conn = self._conn()
        try:
            evidencia = conn.execute(
                "SELECT * FROM investigacao_evidencias "
                "WHERE id = ? AND investigacao_id = ?",
                (evidencia_id, investigacao_id),
            ).fetchone()
            if evidencia is None:
                raise LookupError("evidência não encontrada")
            agora = _agora()
            conn.execute(
                "UPDATE investigacao_evidencias "
                "SET revalidado_em = ?, revalidado_sha256 = ? WHERE id = ?",
                (agora, sha_atual, evidencia_id),
            )
            self._historico(
                conn,
                investigacao_id,
                "evidencia_revalidada",
                evidencia["revalidado_sha256"],
                sha_atual,
                autor,
                detalhe=str(evidencia_id),
            )
            conn.execute(
                "UPDATE investigacoes SET updated_at = ? WHERE id = ?",
                (agora, investigacao_id),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # --------------------------------------------------------------- documentos
    def adicionar_documento(
        self, investigacao_id: int, dados: dict[str, Any]
    ) -> int:
        conn = self._conn()
        try:
            if conn.execute(
                "SELECT 1 FROM investigacoes WHERE id = ?", (investigacao_id,)
            ).fetchone() is None:
                raise LookupError("investigação não encontrada")
            agora = _agora()
            cursor = conn.execute(
                """
                INSERT INTO investigacao_documentos
                    (investigacao_id, titulo, caminho, sha256, descricao, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    investigacao_id,
                    dados["titulo"],
                    dados["caminho"],
                    dados.get("sha256"),
                    dados.get("descricao"),
                    agora,
                ),
            )
            self._historico(
                conn, investigacao_id, "documento", None, dados["titulo"]
            )
            conn.execute(
                "UPDATE investigacoes SET updated_at = ? WHERE id = ?",
                (agora, investigacao_id),
            )
            conn.commit()
            return int(cursor.lastrowid)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def documentos(self, investigacao_id: int) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(
                conn.execute(
                    "SELECT * FROM investigacao_documentos "
                    "WHERE investigacao_id = ? ORDER BY created_at, id",
                    (investigacao_id,),
                )
            )
        finally:
            conn.close()

    def historico(self, investigacao_id: int) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(
                conn.execute(
                    "SELECT * FROM investigacao_historico "
                    "WHERE investigacao_id = ? ORDER BY created_at, id",
                    (investigacao_id,),
                )
            )
        finally:
            conn.close()

    # ---------------------------------------------------------------- impacto
    def sha_atual(self, competencia: str) -> tuple[str | None, str | None, bool]:
        """SHA/build publicados e se as tabelas de ingestão estão disponíveis."""
        conn = self._conn()
        try:
            try:
                row = conn.execute(
                    """
                    SELECT arquivo_sha256, build_run_id
                      FROM etl_competencia
                     WHERE competencia = ?
                       AND arquivo_sha256 IS NOT NULL
                       AND status IN ('published', 'unchanged')
                     ORDER BY created_at DESC, id DESC
                     LIMIT 1
                    """,
                    (competencia,),
                ).fetchone()
            except sqlite3.OperationalError:
                return None, None, False
            if row is not None:
                return str(row["arquivo_sha256"]), (
                    str(row["build_run_id"]) if row["build_run_id"] else None
                ), True
            try:
                row = conn.execute(
                    """
                    SELECT sha256
                      FROM files
                     WHERE competencia = ? AND sha256 IS NOT NULL
                     ORDER BY id DESC
                     LIMIT 1
                    """,
                    (competencia,),
                ).fetchone()
            except sqlite3.OperationalError:
                return None, None, False
            return (str(row["sha256"]), None, True) if row is not None else (None, None, True)
        finally:
            conn.close()

    def contar_comentarios(self, ids: list[int]) -> dict[int, int]:
        if not ids:
            return {}
        marcadores = ", ".join("?" for _ in ids)
        conn = self._conn()
        try:
            rows = conn.execute(
                f"SELECT investigacao_id, count(*) AS n FROM investigacao_comentarios "
                f"WHERE investigacao_id IN ({marcadores}) GROUP BY investigacao_id",
                ids,
            )
            return {int(row["investigacao_id"]): int(row["n"]) for row in rows}
        finally:
            conn.close()


__all__ = ["CAMPOS_ATUALIZAVEIS", "InvestigacoesRepository"]
