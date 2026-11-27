"""Persistência do monitoramento: favoritos, regras e alertas (Fase 7)."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

from riotransparencia.core.config import Settings
from riotransparencia.db.bootstrap import get_conn
from riotransparencia.db.monitoramento_schema import _DDL, REGRAS_PADRAO


def _agora() -> str:
    return datetime.now(UTC).isoformat()


class MonitoramentoRepository:
    """SQLite operacional; nenhuma linha da folha é copiada."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._schema_ok = False

    def _conn(self) -> sqlite3.Connection:
        conn = get_conn(self._settings)
        if not self._schema_ok:
            try:
                for ddl in _DDL:
                    conn.execute(ddl)
                agora = _agora()
                for regra in REGRAS_PADRAO:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO regras_alerta
                            (chave, nome, descricao, ativo, parametros, versao,
                             created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (
                            regra["chave"],
                            regra["nome"],
                            regra["descricao"],
                            int(regra["ativo"]),
                            json.dumps(regra["parametros"], ensure_ascii=False),
                            agora,
                            agora,
                        ),
                    )
                conn.commit()
                self._schema_ok = True
            except Exception:
                conn.close()
                raise
        return conn

    # ------------------------------------------------------------- favoritos
    def listar_favoritos(self) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(
                conn.execute("SELECT * FROM favoritos ORDER BY tipo, rotulo, alvo")
            )
        finally:
            conn.close()

    def adicionar_favorito(self, tipo: str, alvo: str, rotulo: str | None) -> sqlite3.Row:
        conn = self._conn()
        try:
            conn.execute(
                "INSERT INTO favoritos (tipo, alvo, rotulo, created_at) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(tipo, alvo) DO UPDATE SET rotulo = excluded.rotulo",
                (tipo, alvo, rotulo, _agora()),
            )
            conn.commit()
            return conn.execute(
                "SELECT * FROM favoritos WHERE tipo = ? AND alvo = ?", (tipo, alvo)
            ).fetchone()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def remover_favorito(self, favorito_id: int) -> bool:
        conn = self._conn()
        try:
            cursor = conn.execute("DELETE FROM favoritos WHERE id = ?", (favorito_id,))
            conn.commit()
            return cursor.rowcount > 0
        finally:
            conn.close()

    # ---------------------------------------------------------------- regras
    def listar_regras(self) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(conn.execute("SELECT * FROM regras_alerta ORDER BY chave"))
        finally:
            conn.close()

    def obter_regra(self, chave: str) -> sqlite3.Row | None:
        conn = self._conn()
        try:
            return conn.execute(
                "SELECT * FROM regras_alerta WHERE chave = ?", (chave,)
            ).fetchone()
        finally:
            conn.close()

    def atualizar_regra(self, chave: str, ativo: bool, parametros: dict[str, Any]) -> sqlite3.Row:
        conn = self._conn()
        try:
            atual = conn.execute(
                "SELECT * FROM regras_alerta WHERE chave = ?", (chave,)
            ).fetchone()
            if atual is None:
                raise LookupError("regra não encontrada")
            agora = _agora()
            nova_versao = int(atual["versao"]) + 1
            payload = json.dumps(parametros, ensure_ascii=False, sort_keys=True)
            conn.execute(
                "UPDATE regras_alerta SET ativo = ?, parametros = ?, versao = ?, updated_at = ? "
                "WHERE chave = ?",
                (1 if ativo else 0, payload, nova_versao, agora, chave),
            )
            conn.execute(
                "INSERT INTO regras_alerta_historico "
                "(chave, versao, ativo, parametros, created_at) VALUES (?, ?, ?, ?, ?)",
                (chave, nova_versao, 1 if ativo else 0, payload, agora),
            )
            conn.commit()
            return conn.execute(
                "SELECT * FROM regras_alerta WHERE chave = ?", (chave,)
            ).fetchone()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def historico_regra(self, chave: str) -> list[sqlite3.Row]:
        conn = self._conn()
        try:
            return list(
                conn.execute(
                    "SELECT * FROM regras_alerta_historico WHERE chave = ? "
                    "ORDER BY versao DESC, id DESC",
                    (chave,),
                )
            )
        finally:
            conn.close()

    # --------------------------------------------------------------- alertas
    def upsert_alerta(self, dados: dict[str, Any]) -> None:
        conn = self._conn()
        try:
            agora = _agora()
            conn.execute(
                """
                INSERT INTO alertas
                    (regra_chave, regra_versao, tipo, competencia, alvo, titulo,
                     detalhe, criterio, valor_observado, referencia, severidade,
                     status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'novo', ?, ?)
                ON CONFLICT(regra_chave, competencia, alvo) DO UPDATE SET
                    regra_versao = excluded.regra_versao,
                    titulo = excluded.titulo,
                    detalhe = excluded.detalhe,
                    criterio = excluded.criterio,
                    valor_observado = excluded.valor_observado,
                    referencia = excluded.referencia,
                    severidade = excluded.severidade,
                    updated_at = excluded.updated_at
                """,
                (
                    dados["regra_chave"],
                    dados["regra_versao"],
                    dados["tipo"],
                    dados.get("competencia"),
                    dados.get("alvo"),
                    dados["titulo"],
                    dados.get("detalhe"),
                    dados.get("criterio"),
                    dados.get("valor_observado"),
                    dados.get("referencia"),
                    dados.get("severidade", "info"),
                    agora,
                    agora,
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def listar_alertas(
        self,
        *,
        status: str | None = None,
        competencia: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[sqlite3.Row], int]:
        condicoes: list[str] = []
        parametros: list[Any] = []
        if status:
            condicoes.append("status = ?")
            parametros.append(status)
        if competencia:
            condicoes.append("competencia = ?")
            parametros.append(competencia)
        where = f"WHERE {' AND '.join(condicoes)}" if condicoes else ""
        conn = self._conn()
        try:
            total = int(
                conn.execute(f"SELECT count(*) FROM alertas {where}", parametros).fetchone()[0]
            )
            rows = conn.execute(
                f"SELECT * FROM alertas {where} "
                "ORDER BY CASE severidade WHEN 'alta' THEN 0 WHEN 'atencao' THEN 1 ELSE 2 END, "
                "updated_at DESC, id DESC LIMIT ? OFFSET ?",
                [*parametros, limit, offset],
            ).fetchall()
            return list(rows), total
        finally:
            conn.close()

    def atualizar_status_alerta(self, alerta_id: int, status: str) -> sqlite3.Row | None:
        conn = self._conn()
        try:
            conn.execute(
                "UPDATE alertas SET status = ?, updated_at = ? WHERE id = ?",
                (status, _agora(), alerta_id),
            )
            conn.commit()
            return conn.execute("SELECT * FROM alertas WHERE id = ?", (alerta_id,)).fetchone()
        finally:
            conn.close()

    # ---------------------------------------------------------------- fonte
    def falhas_coleta(self, dias: int) -> list[sqlite3.Row]:
        limite = (datetime.now(UTC) - timedelta(days=dias)).isoformat()
        conn = self._conn()
        try:
            try:
                return list(
                    conn.execute(
                        "SELECT id, file_id, started_at, http_status, error "
                        "FROM download_history WHERE error IS NOT NULL AND started_at >= ? "
                        "ORDER BY started_at DESC LIMIT 100",
                        (limite,),
                    )
                )
            except sqlite3.OperationalError:
                return []
        finally:
            conn.close()

    def falhas_etl(self, dias: int) -> list[sqlite3.Row]:
        limite = (datetime.now(UTC) - timedelta(days=dias)).isoformat()
        conn = self._conn()
        try:
            try:
                return list(
                    conn.execute(
                        "SELECT competencia, status, created_at, motivo_falha "
                        "FROM etl_competencia WHERE status NOT IN ('published','unchanged') "
                        "AND created_at >= ? ORDER BY created_at DESC LIMIT 100",
                        (limite,),
                    )
                )
            except sqlite3.OperationalError:
                return []
        finally:
            conn.close()


__all__ = ["MonitoramentoRepository"]
