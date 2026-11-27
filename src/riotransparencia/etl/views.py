"""Views DuckDB sobre os Parquet publicados (nunca cópias).

O DuckDB não guarda dado: cada view lê ``read_parquet`` e a publicação é
recortada pelo ponteiro ``_meta/competencia`` (D033). Consequências:

- run não publicado (em trânsito ou falho) fica no disco mas **fora** das
  views, porque não aparece no ponteiro;
- atualizar o ponteiro reflete imediatamente em toda consulta;
- nenhum ``CREATE TABLE AS SELECT`` no caminho analítico (ARCHITECTURE §8.1).

Views criadas:

- ``fact_pagamento`` / ``v_pagamento`` — fato filtrado pelo ponteiro;
- ``v_chave_registro`` — grão da chave de negócio
  ``(competencia, matricula, sigla_ua, tipo_folha)``;
- ``v_desvio_liquido`` — desvio contábil derivado, sem alterar nenhum valor;
- ``v_folha_conjunto`` — fato ⋈ conjuntos versionados (``folha_mensal@1``,
  ``complementos@1``), com ``conjunto_id``/``conjunto_versao`` em cada linha;
- ``v_unidade`` — grão ``(competencia, conjunto_id, conjunto_versao,
  sigla_ua)``: contagens, somas e faixa de linhas por unidade;
- ``v_vinculo_competencia`` — grão ``(competencia, conjunto_id,
  conjunto_versao, matricula, sigla_ua)``: medidas do vínculo no mês e flag de
  chave múltipla;
- ``v_matricula_competencia`` — grão ``(competencia, conjunto_id,
  conjunto_versao, matricula)``: medidas da matrícula no mês, quantidade de
  vínculos distintos (``vinculos_distintos``) e flags de chave múltipla e de
  líquido negativo.

As três views agregadas **não** traduzem ``sigla_ua`` para órgão/área. Esse
mapeamento vive em ``analytics.mapeamento`` e é aplicado no serviço analítico;
importá-lo daqui criaria dependência circular ``etl → analytics``. As views
expõem apenas o grão e as medidas, sempre com ``conjunto_id``/``conjunto_versao``
para que o consumidor saiba qual recorte versionado está sendo somado.

Sessão: uma conexão DuckDB em memória por diretório de dados, protegida por
lock (a conexão DuckDB não é segura para uso concorrente). ``temp_directory``
fica dentro de ``data/`` (D036: dado pessoal não transita pelo ``%TEMP%``).
"""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb

from riotransparencia.core.config import Settings, get_settings

logger = logging.getLogger(__name__)



def _sql_string(value: str | Path) -> str:
    """Literal SQL com aspas simples escapadas e caminho em formato POSIX."""
    text = str(value).replace("\\", "/").replace("'", "''")
    return f"'{text}'"


def _load_conjuntos(settings: Settings) -> list[dict[str, Any]]:
    directory = settings.parquet_meta_dir / "conjuntos"
    if not directory.exists():
        return []
    conjuntos: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            conjuntos.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return conjuntos


def _conjunto_select(conjunto: dict[str, Any]) -> str:
    tipos = [str(tipo) for tipo in conjunto.get("tipos_incluidos", [])]
    excluidos = [str(tipo) for tipo in conjunto.get("tipos_excluidos", [])]
    modo = conjunto.get("modo_membership", "inclusao")
    if modo == "exclusao":
        if excluidos:
            listed = ", ".join(_sql_string(t) for t in excluidos)
            predicate = f"p.tipo_folha NOT IN ({listed})"
        else:
            predicate = "TRUE"
    else:
        predicate = (
            f"p.tipo_folha IN ({', '.join(_sql_string(t) for t in tipos)})"
            if tipos
            else "FALSE"
        )
    return (
        "SELECT p.*, "
        f"{_sql_string(str(conjunto['id']))} AS conjunto_id, "
        f"{int(conjunto['versao'])} AS conjunto_versao "
        f"FROM v_pagamento AS p WHERE {predicate}"
    )


def _views_sql(settings: Settings) -> list[str]:
    fact_glob = settings.fact_dir.as_posix() + "/competencia=*/run=*/data.parquet"
    meta_pointer = (settings.parquet_meta_dir / "competencia" / "data.parquet").as_posix()
    conjuntos = _load_conjuntos(settings)
    if conjuntos:
        folha_sql = "\nUNION ALL\n".join(_conjunto_select(c) for c in conjuntos)
    else:
        folha_sql = (
            "SELECT p.*, CAST(NULL AS VARCHAR) AS conjunto_id, "
            "CAST(NULL AS INTEGER) AS conjunto_versao FROM v_pagamento AS p WHERE FALSE"
        )

    return [
        f"""
        CREATE OR REPLACE VIEW fact_pagamento AS
        SELECT f.*
          FROM read_parquet({_sql_string(fact_glob)}, union_by_name = true,
                            hive_partitioning = false) AS f
          JOIN read_parquet({_sql_string(meta_pointer)}) AS m
            ON f.competencia = m.competencia
           AND f.etl_run_id  = m.etl_run_id
        """,
        "CREATE OR REPLACE VIEW v_pagamento AS SELECT * FROM fact_pagamento",
        """
        CREATE OR REPLACE VIEW v_chave_registro AS
        SELECT competencia,
               matricula,
               sigla_ua,
               tipo_folha,
               count(*)                         AS registros,
               min(source_line)                 AS primeira_linha,
               max(source_line)                 AS ultima_linha,
               max(registros_na_chave)          AS registros_na_chave,
               count(DISTINCT arquivo_sha256)   AS arquivos,
               sum(valor_bruto)                 AS soma_bruto,
               sum(valor_liquido)               AS soma_liquido
          FROM v_pagamento
         GROUP BY competencia, matricula, sigla_ua, tipo_folha
        """,
        """
        CREATE OR REPLACE VIEW v_desvio_liquido AS
        SELECT competencia,
               source_line,
               arquivo_sha256,
               etl_run_id,
               matricula,
               sigla_ua,
               tipo_folha,
               valor_bruto,
               desc_prev,
               desc_ir,
               outros_desc,
               desc_teto,
               valor_liquido,
               (valor_bruto - desc_prev - desc_ir - outros_desc - desc_teto)
                   - valor_liquido                AS desvio_liquido,
               ((valor_bruto - desc_prev - desc_ir - outros_desc - desc_teto)
                   - valor_liquido) = 0           AS liquido_confere,
               registros_na_chave,
               multiplos_registros,
               dup_exata_grupo,
               dup_primario
          FROM v_pagamento
        """,
        f"CREATE OR REPLACE VIEW v_folha_conjunto AS\n{folha_sql}",
        """
        CREATE OR REPLACE VIEW v_unidade AS
        SELECT competencia,
               conjunto_id,
               conjunto_versao,
               sigla_ua,
               count(*)                     AS registros,
               count(DISTINCT matricula)    AS matriculas_distintas,
               count(DISTINCT tipo_folha)   AS tipos_distintos,
               sum(valor_bruto)             AS soma_bruto,
               sum(valor_liquido)           AS soma_liquido,
               min(source_line)             AS primeira_linha,
               max(source_line)             AS ultima_linha
          FROM v_folha_conjunto
         GROUP BY competencia, conjunto_id, conjunto_versao, sigla_ua
        """,
        """
        CREATE OR REPLACE VIEW v_vinculo_competencia AS
        SELECT competencia,
               conjunto_id,
               conjunto_versao,
               matricula,
               sigla_ua,
               count(*)                     AS registros,
               count(DISTINCT tipo_folha)   AS tipos_distintos,
               sum(valor_bruto)             AS soma_bruto,
               sum(valor_liquido)           AS soma_liquido,
               min(source_line)             AS primeira_linha,
               max(source_line)             AS ultima_linha,
               bool_or(multiplos_registros) AS tem_chave_multipla
          FROM v_folha_conjunto
         GROUP BY competencia, conjunto_id, conjunto_versao, matricula, sigla_ua
        """,
        """
        CREATE OR REPLACE VIEW v_matricula_competencia AS
        SELECT competencia,
               conjunto_id,
               conjunto_versao,
               matricula,
               count(*)                     AS registros,
               count(DISTINCT sigla_ua)     AS vinculos_distintos,
               count(DISTINCT tipo_folha)   AS tipos_distintos,
               sum(valor_bruto)             AS soma_bruto,
               sum(valor_liquido)           AS soma_liquido,
               min(valor_bruto)             AS minimo_bruto,
               max(valor_bruto)             AS maximo_bruto,
               bool_or(multiplos_registros) AS tem_chave_multipla,
               bool_or(valor_liquido < 0)   AS tem_liquido_negativo
          FROM v_folha_conjunto
         GROUP BY competencia, conjunto_id, conjunto_versao, matricula
        """,
    ]


@dataclass
class AnalyticsSession:
    """Conexão única + lock; toda consulta passa por ``query``/``query_df``.

    ``close`` é idempotente e marca o objeto como fechado. Uma sessão fechada
    não pode ser reutilizada: ``query``/``query_df``/``columns`` levantam
    ``duckdb.ConnectionException`` e ``open_session`` devolve uma sessão nova.
    """

    connection: duckdb.DuckDBPyConnection
    lock: threading.Lock
    parquet_dir: Path
    _closed: bool = False

    @property
    def closed(self) -> bool:
        """``True`` depois de ``close`` (ou de uma falha de fechamento)."""
        return self._closed

    def _ensure_open(self) -> None:
        if self._closed:
            raise duckdb.ConnectionException("sessão DuckDB já foi fechada.")

    def query(self, sql: str, params: list[Any] | None = None) -> list[tuple]:
        with self.lock:
            self._ensure_open()
            return self.connection.execute(sql, params or []).fetchall()

    def query_df(self, sql: str, params: list[Any] | None = None):
        """Executa e devolve ``polars.DataFrame`` (sem expor a conexão)."""
        with self.lock:
            self._ensure_open()
            return self.connection.execute(sql, params or []).pl()

    def columns(self, view: str) -> list[str]:
        with self.lock:
            self._ensure_open()
            cursor = self.connection.execute(f"SELECT * FROM {view} LIMIT 0")
            return [item[0] for item in cursor.description]

    def close(self) -> None:
        """Fecha a conexão e marca a sessão; chamadas repetidas são no-op."""
        with self.lock:
            if self._closed:
                return
            try:
                self.connection.close()
            except Exception as exc:  # noqa: BLE001 — fechar nunca deve falhar o processo
                logger.debug("Falha ao fechar conexão DuckDB: %s", type(exc).__name__)
            finally:
                self._closed = True


_SESSIONS: dict[str, AnalyticsSession] = {}
_SESSIONS_LOCK = threading.Lock()


def open_session(settings: Settings | None = None) -> AnalyticsSession:
    """Abre (ou devolve) a sessão com as views registradas.

    A chave do cache é o diretório Parquet: testes com ``data_dir`` temporário
    nunca compartilham sessão com a base real.
    """
    settings = settings or get_settings()
    key = str(settings.parquet_dir.resolve())
    with _SESSIONS_LOCK:
        existing = _SESSIONS.get(key)
        if existing is not None and not existing.closed:
            return existing
        if existing is not None:
            # Sessão fechada externamente (reset_sessions, script, falha):
            # nunca devolver a conexão morta; substitui por uma nova.
            _SESSIONS.pop(key, None)

        settings.duckdb_tmp_dir.mkdir(parents=True, exist_ok=True)
        connection = duckdb.connect(database=":memory:")
        connection.execute(f"SET temp_directory = {_sql_string(settings.duckdb_tmp_dir)}")
        if settings.duckdb_memory:
            connection.execute(f"SET memory_limit = {_sql_string(settings.duckdb_memory)}")
        for statement in _views_sql(settings):
            connection.execute(statement)
        session = AnalyticsSession(
            connection=connection,
            lock=threading.Lock(),
            parquet_dir=settings.parquet_dir,
        )
        _SESSIONS[key] = session
        return session


def reset_sessions() -> None:
    """Fecha e descarta todas as sessões (usado em testes e no shutdown)."""
    with _SESSIONS_LOCK:
        for session in _SESSIONS.values():
            try:
                session.close()
            except Exception as exc:  # noqa: BLE001 — fechar nunca deve falhar o processo
                logger.debug("Falha ao fechar sessão DuckDB: %s", type(exc).__name__)
        _SESSIONS.clear()


__all__ = ["AnalyticsSession", "open_session", "reset_sessions"]
