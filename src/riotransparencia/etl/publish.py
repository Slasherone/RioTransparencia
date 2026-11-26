"""Publicação atômica: manifesto → ponteiro ``_meta`` → SQLite.

A regra de ouro (ARCHITECTURE §3.2): o estado publicado é definido por **um**
arquivo pequeno, substituído atomicamente — ``_meta/competencia/data.parquet``
(1 linha por competência). Enquanto ele não muda, leitores continuam vendo o
build anterior, mesmo que exista um diretório de run novo no disco.

Ordem executada por ``publish``:

1. ``quality.json`` no diretório do run (relatório agregado);
2. ``manifest.json`` no diretório do run (elo build ↔ fonte);
3. cópia do manifesto em ``_meta/manifests/<etl_run_id>.json``;
4. ponteiro ``_meta/competencia/data.parquet`` (upsert + ``os.replace``);
5. linha em ``etl_competencia`` (SQLite).

Falha em 4 não move o ponteiro. Falha em 5 restaura os bytes anteriores do
ponteiro: divergência entre ponteiro e SQLite nunca fica silenciosa (D033).

Conjuntos de folha são gravados uma vez por versão (``_meta/conjuntos/<id>@<v>.json``);
se o arquivo existir com conteúdo diferente, a publicação falha — a definição de
um conjunto é imutável por versão.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

from riotransparencia.core.config import Settings
from riotransparencia.etl.canonical import atomic_write_bytes, replace_with_retry
from riotransparencia.etl.errors import PublishError
from riotransparencia.etl.versions import (
    CONJUNTOS,
    ETL_VERSION,
    LAYOUT_VERSION,
    conjunto_filename,
)

logger = logging.getLogger(__name__)

POINTER_FILENAME = "data.parquet"
POINTER_SCHEMA: dict[str, pl.DataType] = {
    "competencia": pl.Int32,
    "arquivo_sha256": pl.String,
    "etl_run_id": pl.String,
    "layout_version": pl.Int32,
    "etl_version": pl.String,
    "rows": pl.Int64,
    "built_at": pl.String,
    "source_origin": pl.String,
    "manifest_path": pl.String,
    "build_fingerprint": pl.String,
}


@dataclass(frozen=True)
class PublishResult:
    competencia: str
    etl_run_id: str
    pointer_path: Path
    manifest_path: Path
    previous_etl_run_id: str | None
    published_at: str


def pointer_path(settings: Settings) -> Path:
    return settings.parquet_meta_dir / "competencia" / POINTER_FILENAME


def conjuntos_dir(settings: Settings) -> Path:
    return settings.parquet_meta_dir / "conjuntos"


def read_pointer(settings: Settings) -> dict[str, dict[str, Any]]:
    """Lê o ponteiro vigente; ``{}`` se ainda não existe. Corrupção é erro."""
    path = pointer_path(settings)
    if not path.exists():
        return {}
    try:
        frame = pl.read_parquet(path)
    except Exception as exc:  # noqa: BLE001
        raise PublishError(
            f"ponteiro _meta/competencia ilegível ({type(exc).__name__}); "
            "reexecute o build ou restaure o ponteiro"
        ) from None
    missing = [name for name in POINTER_SCHEMA if name not in frame.columns]
    if missing:
        raise PublishError(
            "ponteiro _meta/competencia com schema incompatível",
            # colunas são metadados, não dado pessoal
        )
    return {str(row["competencia"]): row for row in frame.iter_rows(named=True)}


def write_conjuntos(settings: Settings) -> list[Path]:
    """Grava (uma vez) os conjuntos versionados; divergência é erro."""
    directory = conjuntos_dir(settings)
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for conjunto in CONJUNTOS:
        path = directory / conjunto_filename(conjunto)
        payload = json.dumps(conjunto, ensure_ascii=False, indent=2, sort_keys=True)
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise PublishError(
                    f"conjunto versionado ilegível: {path.name} ({type(exc).__name__})"
                ) from None
            if existing != conjunto:
                raise PublishError(
                    f"conjunto {path.name} já existe com definição diferente; "
                    "crie uma nova versão em vez de redefinir"
                )
            written.append(path)
            continue
        atomic_write_bytes(path, payload.encode("utf-8"))
        written.append(path)
    return written


def _pointer_frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=POINTER_SCHEMA)


def _write_pointer(settings: Settings, rows: dict[str, dict[str, Any]]) -> Path:
    """Substitui o ponteiro por um arquivo de 1 linha por competência."""
    path = pointer_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = [rows[key] for key in sorted(rows)]
    frame = _pointer_frame(ordered)
    tmp = path.with_name(f".{path.name}.tmp-{datetime.now(UTC).timestamp()}")
    try:
        frame.write_parquet(tmp, compression="zstd", compression_level=3)
        replace_with_retry(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def publish(
    *,
    settings: Settings,
    conn: sqlite3.Connection,
    competencia: str,
    etl_run_id: str,
    build_run_id: str,
    fingerprint: str,
    arquivo_sha256: str,
    rows: int,
    duplicate_groups: int,
    duplicate_extra_rows: int,
    keys_multiple: int,
    source_origin: str,
    manifest: dict[str, Any],
    quality: dict[str, Any],
    run_dir_path: Path,
    run_id: str,
    duration_ms: int,
) -> PublishResult:
    """Publica um build completo e validado, na ordem manifesto → ponteiro → SQLite.

    ``manifest`` já deve conter caminhos relativos a ``data/``. Levanta
    ``PublishError`` sem deixar ponteiro inconsistente.
    """
    from riotransparencia.etl import store

    run_dir_path = Path(run_dir_path)
    published_at = datetime.now(UTC).isoformat(timespec="seconds")

    # 1-2. qualidade + manifesto dentro do run (build imutável)
    quality_path = run_dir_path / "quality.json"
    atomic_write_bytes(
        quality_path,
        json.dumps(quality, ensure_ascii=False, indent=2).encode("utf-8"),
    )
    manifest_payload = dict(manifest)
    manifest_payload["quality_path"] = "quality.json"
    manifest_path = run_dir_path / "manifest.json"
    encoded = json.dumps(manifest_payload, ensure_ascii=False, indent=2).encode("utf-8")
    atomic_write_bytes(manifest_path, encoded)

    # 3. cópia auditável em _meta/manifests
    pointer_file = pointer_path(settings)
    previous_bytes = pointer_file.read_bytes() if pointer_file.exists() else None
    pointer_rows = read_pointer(settings)
    previous_run = pointer_rows.get(competencia, {}).get("etl_run_id")

    meta_manifest = settings.parquet_meta_dir / "manifests" / f"{etl_run_id}.json"
    if meta_manifest.exists() and meta_manifest.read_bytes() != encoded:
        # Manifesto diferente para o mesmo run id: só é aceitável se o ponteiro
        # ainda NÃO referencia este run (build órfão de uma publicação
        # interrompida). Build publicado nunca é sobrescrito.
        if previous_run == etl_run_id:
            raise PublishError(
                f"manifesto de {etl_run_id} já existe com conteúdo diferente; "
                "build publicado é imutável"
            )
        logger.warning(
            "Reescrevendo manifesto de build órfão %s (publicação anterior interrompida).",
            etl_run_id,
        )
        atomic_write_bytes(meta_manifest, encoded)
    elif not meta_manifest.exists():
        atomic_write_bytes(meta_manifest, encoded)

    # 4. ponteiro (publicação propriamente dita)
    pointer_rows[competencia] = {
        "competencia": int(competencia),
        "arquivo_sha256": arquivo_sha256,
        "etl_run_id": etl_run_id,
        "layout_version": LAYOUT_VERSION,
        "etl_version": ETL_VERSION,
        "rows": int(rows),
        "built_at": published_at,
        "source_origin": source_origin,
        "manifest_path": (
            settings.parquet_meta_dir / "manifests" / f"{etl_run_id}.json"
        ).relative_to(settings.data_dir).as_posix(),
        "build_fingerprint": fingerprint,
    }
    try:
        _write_pointer(settings, pointer_rows)
    except Exception as exc:  # noqa: BLE001
        raise PublishError(
            f"falha ao substituir o ponteiro _meta ({type(exc).__name__})"
        ) from None

    # 5. registro operacional; desfaz o ponteiro se o SQLite falhar
    try:
        store.record_competencia(
            conn,
            run_id=run_id,
            competencia=competencia,
            status="published",
            build_run_id=build_run_id,
            fingerprint=fingerprint,
            arquivo_sha256=arquivo_sha256,
            rows=rows,
            duplicate_groups=duplicate_groups,
            duplicate_extra_rows=duplicate_extra_rows,
            keys_multiple=keys_multiple,
            parquet_path=(run_dir_path / "data.parquet")
            .relative_to(settings.data_dir)
            .as_posix(),
            manifest_path=manifest_path.relative_to(settings.data_dir).as_posix(),
            duration_ms=duration_ms,
        )
    except Exception as exc:  # noqa: BLE001
        if previous_bytes is None:
            pointer_file.unlink(missing_ok=True)
        else:
            atomic_write_bytes(pointer_file, previous_bytes)
        raise PublishError(
            f"falha ao registrar publicação no SQLite ({type(exc).__name__}); "
            "ponteiro restaurado"
        ) from None

    return PublishResult(
        competencia=competencia,
        etl_run_id=etl_run_id,
        pointer_path=pointer_file,
        manifest_path=manifest_path,
        previous_etl_run_id=str(previous_run) if previous_run else None,
        published_at=published_at,
    )


__all__ = [
    "POINTER_FILENAME",
    "POINTER_SCHEMA",
    "PublishResult",
    "conjuntos_dir",
    "pointer_path",
    "publish",
    "read_pointer",
    "write_conjuntos",
]
