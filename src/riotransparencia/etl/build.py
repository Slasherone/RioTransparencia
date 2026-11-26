"""Staging → fato Parquet, com flags de contexto global e fingerprint lógico.

Layout (DATA_MODEL §11):

    data/parquet/fact_pagamento/competencia=<YYYYMM>/run=<etl_run_id>/data.parquet

Regras materializadas aqui:

- ordem física de origem preservada (``source_line`` crescente);
- ``registros_na_chave`` = número de linhas com a mesma
  ``(matricula, sigla_ua, tipo_folha)`` **dentro da competência** — a tripla não
  é única (D024/D027), então esse contexto precisa ser calculado e armazenado;
- ``dup_exata_grupo`` = 16 primeiros hex do MD5 dos 10 campos brutos, apenas
  para grupos com 2+ membros; ``dup_primario`` = menor ``source_line`` do grupo.
  Registros não são removidos: consolidar é decisão do indicador, não do ETL;
- ``multiplos_registros`` = ``registros_na_chave > 1`` (flag de
  multiplicidade, nunca consolidada);
- ``desvio_liquido``/``liquido_confere`` **não** são armazenados: são expressão
  local, calculada na view (D032/D034).

Idempotência: ``content_fingerprint`` é lógico (hash das colunas de negócio,
ordenadas por ``source_line``), não byte a byte — Parquet não é determinístico
(ARCHITECTURE §9.2).
"""

from __future__ import annotations

import array
import hashlib
import json
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

from riotransparencia.etl.canonical import sha256_file
from riotransparencia.etl.errors import StagingError
from riotransparencia.etl.parse import ParseResult
from riotransparencia.etl.versions import (
    DUP_KEY_COLUMNS,
    ETL_VERSION,
    KEY_COLUMNS,
    LAYOUT_VERSION,
    STAGING_SCHEMA_VERSION,
)

FACT_FILENAME = "data.parquet"
MANIFEST_FILENAME = "manifest.json"
QUALITY_FILENAME = "quality.json"
BUILDING_MARKER = ".building"

#: Colunas do fato, na ordem canônica (DATA_MODEL §11 + flags exigidas).
#: ``multiplos_registros`` é aditivo em relação à tabela do documento e é
#: derivado de ``registros_na_chave`` (mesmo conteúdo, exposto para filtro).
FACT_COLUMNS: tuple[str, ...] = (
    "competencia",
    "source_line",
    "arquivo_sha256",
    "etl_run_id",
    "matricula",
    "nome",
    "sigla_ua",
    "tipo_folha",
    "valor_bruto",
    "desc_prev",
    "desc_ir",
    "outros_desc",
    "desc_teto",
    "valor_liquido",
    "registros_na_chave",
    "multiplos_registros",
    "dup_exata_grupo",
    "dup_primario",
    "aspa_literal",
)

#: Colunas usadas no fingerprint de conteúdo (tudo que é negócio, sem run id).
FINGERPRINT_COLUMNS: tuple[str, ...] = tuple(c for c in FACT_COLUMNS if c != "etl_run_id")

_NON_NULL_COLUMNS: tuple[str, ...] = tuple(
    c for c in FACT_COLUMNS if c not in ("dup_exata_grupo", "dup_primario")
)


@dataclass(frozen=True)
class BuildResult:
    """Resultado da escrita do fato de uma competência."""

    competencia: str
    etl_run_id: str
    run_dir: Path
    parquet_path: Path
    parquet_sha256: str
    content_fingerprint: str
    rows: int
    duplicate_groups: int
    duplicate_extra_rows: int
    keys_multiple: int
    rows_in_multiple_keys: int
    schema: dict[str, str]
    duration_ms: int


def run_dir(fact_root: Path, competencia: str, etl_run_id: str) -> Path:
    """Diretório imutável do build (``competencia=…/run=…``)."""
    return Path(fact_root) / f"competencia={competencia}" / f"run={etl_run_id}"


def _duplicate_group_ids(frame: pl.DataFrame) -> tuple[pl.DataFrame, int, int]:
    """Anota ``dup_exata_grupo``/``dup_primario`` para duplicidade exata.

    Compara os 10 campos **brutos** (texto), não os tipados: diferenças de
    formatação que o tipo esconderia continuam visíveis. Devolve o frame e as
    contagens (grupos, linhas extras).
    """
    key = list(DUP_KEY_COLUMNS)
    members = frame.filter(pl.len().over(key) > 1)
    if members.height == 0:
        return (
            frame.with_columns(
                pl.lit(None, dtype=pl.String).alias("dup_exata_grupo"),
                pl.lit(None, dtype=pl.Boolean).alias("dup_primario"),
            ),
            0,
            0,
        )

    groups = members.group_by(key).agg(
        pl.len().alias("__n"),
        pl.col("source_line").min().alias("__primeira"),
    )
    group_ids = [
        hashlib.md5("\x1f".join(str(value) for value in row).encode("utf-8")).hexdigest()[:16]
        for row in groups.select(key).rows()
    ]
    groups = groups.with_columns(pl.Series("dup_exata_grupo", group_ids, dtype=pl.String))
    annotated = frame.join(
        groups.select([*key, "dup_exata_grupo", "__primeira"]), on=key, how="left"
    ).with_columns(
        (pl.col("source_line") == pl.col("__primeira")).alias("dup_primario")
    )
    annotated = annotated.drop("__primeira")
    extra_rows = members.height - groups.height
    return annotated, groups.height, extra_rows


def _content_fingerprint(frame: pl.DataFrame) -> str:
    """Hash determinístico das colunas de negócio, na ordem de origem.

    ``hash_rows`` com semente fixa + serialização little-endian dos inteiros de
    64 bits. Depende do dado, não do escritor Parquet.
    """
    ordered = frame.sort("source_line")
    try:
        hashes = (
            ordered.select(list(FINGERPRINT_COLUMNS)).hash_rows(seed=0).to_list()
        )
    except Exception as exc:  # noqa: BLE001
        raise StagingError(
            f"cálculo do fingerprint falhou ({type(exc).__name__})"
        ) from None
    values = array.array("Q", (int(value) for value in hashes))
    if sys.byteorder != "little":
        values.byteswap()
    digest = hashlib.sha256(values.tobytes())
    digest.update(f"rows={ordered.height}".encode("ascii"))
    return digest.hexdigest()


def _kv_metadata(
    *, competencia: str, parsed: ParseResult, etl_run_id: str, content_fingerprint: str,
    source_origin: str, built_at: str,
) -> dict[str, str]:
    """Metadados KV do Parquet (DATA_MODEL §14.3), legíveis sem o SQLite."""
    return {
        "layout_version": str(LAYOUT_VERSION),
        "etl_version": ETL_VERSION,
        "staging_schema_version": str(STAGING_SCHEMA_VERSION),
        "etl_run_id": etl_run_id,
        "competencia": competencia,
        "arquivo_nome": parsed.arquivo_nome,
        "arquivo_sha256": parsed.arquivo_sha256,
        "source_rows": str(parsed.rows),
        "content_fingerprint": content_fingerprint,
        "built_at": built_at,
        "source_origin": source_origin,
    }


def build_competencia(
    *,
    competencia: str,
    parsed: ParseResult,
    fact_root: Path,
    etl_run_id: str,
    source_origin: str = "catalogo",
) -> BuildResult:
    """Lê o staging, calcula flags e grava ``data.parquet`` do run.

    Não publica: manifesto e ponteiro são responsabilidade de ``etl.publish``.
    Se o diretório do run já contém um parquet (build interrompido), ele é
    reescrito por ser o mesmo conteúdo endereçado; build **publicado** com
    manifesto nunca é tocado (o chamador reutiliza o fingerprint).
    """
    started = time.perf_counter()
    try:
        frame = pl.read_parquet(parsed.staging_path)
    except Exception as exc:  # noqa: BLE001
        raise StagingError(f"staging ilegível ({type(exc).__name__})") from None

    if frame.height != parsed.rows:
        raise StagingError(
            "staging com contagem de linhas divergente do parse",
            detalhes={"esperado": parsed.rows, "lido": frame.height},
        )

    frame = frame.with_columns(
        pl.len().over(list(KEY_COLUMNS)).cast(pl.Int32).alias("registros_na_chave")
    )
    frame, duplicate_groups, duplicate_extra_rows = _duplicate_group_ids(frame)
    frame = frame.with_columns(
        (pl.col("registros_na_chave") > 1).alias("multiplos_registros")
    )

    keys_multiple = int(
        frame.group_by(list(KEY_COLUMNS)).agg(pl.len().alias("__n")).filter(
            pl.col("__n") > 1
        ).height
    )
    rows_in_multiple_keys = int((frame["registros_na_chave"] > 1).sum())

    fact = frame.select(
        pl.lit(int(competencia)).cast(pl.Int32).alias("competencia"),
        pl.col("source_line").cast(pl.Int32),
        pl.col("arquivo_sha256"),
        pl.lit(etl_run_id).alias("etl_run_id"),
        pl.col("matricula"),
        pl.col("nome"),
        pl.col("sigla_ua"),
        pl.col("tipo_folha"),
        pl.col("valor_bruto"),
        pl.col("desc_prev"),
        pl.col("desc_ir"),
        pl.col("outros_desc"),
        pl.col("desc_teto"),
        pl.col("valor_liquido"),
        pl.col("registros_na_chave").cast(pl.Int16),
        pl.col("multiplos_registros"),
        pl.col("dup_exata_grupo"),
        pl.col("dup_primario"),
        pl.col("aspa_literal"),
    )

    missing = [c for c in _NON_NULL_COLUMNS if fact[c].null_count()]
    if missing:
        raise StagingError(
            "coluna obrigatória do fato contém nulo",
            detalhes={"colunas_com_nulo": missing},
        )

    content_fingerprint = _content_fingerprint(fact)
    built_at = datetime.now(UTC).isoformat(timespec="seconds")
    metadata = _kv_metadata(
        competencia=competencia,
        parsed=parsed,
        etl_run_id=etl_run_id,
        content_fingerprint=content_fingerprint,
        source_origin=source_origin,
        built_at=built_at,
    )

    destination = run_dir(fact_root, competencia, etl_run_id)
    destination.mkdir(parents=True, exist_ok=True)
    manifest_file = destination / MANIFEST_FILENAME
    if manifest_file.exists():
        # Run já existe: só pode ser reconstruído se o conteúdo lógico é o
        # mesmo (retentativa de publicação interrompida). Conteúdo diferente
        # sob o mesmo id significaria regra nova sem ETL_VERSION novo.
        try:
            existing = json.loads(manifest_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
        if existing.get("content_fingerprint") not in (None, content_fingerprint):
            raise StagingError(
                "run já existe com conteúdo lógico diferente; "
                "incremente ETL_VERSION (build publicado é imutável)"
            )
    marker = destination / BUILDING_MARKER
    marker.write_text(built_at, encoding="utf-8")
    parquet_path = destination / FACT_FILENAME
    tmp = destination / f".{FACT_FILENAME}.tmp-{time.time_ns()}"
    try:
        fact.write_parquet(
            tmp,
            compression="zstd",
            compression_level=3,
            row_group_size=131072,
            statistics=True,
            metadata=metadata,
        )
        from riotransparencia.etl.canonical import replace_with_retry

        replace_with_retry(tmp, parquet_path)
    finally:
        tmp.unlink(missing_ok=True)

    return BuildResult(
        competencia=competencia,
        etl_run_id=etl_run_id,
        run_dir=destination,
        parquet_path=parquet_path,
        parquet_sha256=sha256_file(parquet_path),
        content_fingerprint=content_fingerprint,
        rows=fact.height,
        duplicate_groups=duplicate_groups,
        duplicate_extra_rows=duplicate_extra_rows,
        keys_multiple=keys_multiple,
        rows_in_multiple_keys=rows_in_multiple_keys,
        schema={name: str(dtype) for name, dtype in fact.schema.items()},
        duration_ms=int((time.perf_counter() - started) * 1000),
    )


def build_manifest(
    *,
    build: BuildResult,
    parsed: ParseResult,
    data_dir: Path,
    source_origin: str,
    quality: dict[str, Any],
) -> dict[str, Any]:
    """Conteúdo do ``manifest.json`` (elo auditável entre fonte, staging e fato)."""

    def relative(path: Path) -> str:
        try:
            return Path(path).resolve().relative_to(Path(data_dir).resolve()).as_posix()
        except ValueError:
            return Path(path).name

    return {
        "competencia": build.competencia,
        "arquivo_nome": parsed.arquivo_nome,
        "arquivo_sha256": parsed.arquivo_sha256,
        "staging_path": relative(parsed.staging_path),
        "staging_schema_version": STAGING_SCHEMA_VERSION,
        "staging_schema_fingerprint": parsed.schema_fingerprint,
        "parquet_path": relative(build.parquet_path),
        "parquet_sha256": build.parquet_sha256,
        "rows": build.rows,
        "etl_run_id": build.etl_run_id,
        "etl_version": ETL_VERSION,
        "layout_version": LAYOUT_VERSION,
        "content_fingerprint": build.content_fingerprint,
        "duplicate_groups": build.duplicate_groups,
        "duplicate_extra_rows": build.duplicate_extra_rows,
        "keys_multiple": build.keys_multiple,
        "rows_in_multiple_keys": build.rows_in_multiple_keys,
        "source_origin": source_origin,
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "quality": quality,
    }


__all__ = [
    "BUILDING_MARKER",
    "FACT_COLUMNS",
    "FACT_FILENAME",
    "MANIFEST_FILENAME",
    "QUALITY_FILENAME",
    "BuildResult",
    "build_competencia",
    "build_manifest",
    "run_dir",
]
