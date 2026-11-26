"""Orquestração do build: lock, reconciliação, parse → build → validate → publish.

Porta de entrada pública do pacote (``etl.run.build``). Regras:

- **Idempotência** — o build é endereçado por conteúdo. ``fingerprint`` combina
  SHA-256 do arquivo, ``ETL_VERSION``, ``LAYOUT_VERSION``,
  ``STAGING_SCHEMA_VERSION`` e a versão/hash dos conjuntos de folha. Se o
  fingerprint do ponteiro vigente é o mesmo e o diretório do run existe, a
  competência fica ``unchanged``: nada é regravado nem republicado.
- **Um build novo por mudança** — arquivo novo/alterado na fonte, ETL ou
  conjunto alterado geram ``etl_run_id`` novo; o run anterior permanece no
  disco e só o ponteiro muda.
- **Falha isolada** — invariante violado em uma competência a marca como
  ``failed`` com motivo agregado; as demais seguem. O CLI retorna 1 se qualquer
  uma falhou.
- **Lock único** — ``data/metadata/etl.lock`` com PID e timestamp; lock órfão
  exige ``--force-unlock`` explícito (ARCHITECTURE §9.8).

Nada aqui imprime valores de linha: log e resultados carregam competência,
status, contagens, duração e SHA-8.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from riotransparencia.core.config import Settings, get_settings
from riotransparencia.etl import publish as publish_mod
from riotransparencia.etl import store
from riotransparencia.etl.build import build_competencia, build_manifest, run_dir
from riotransparencia.etl.canonical import (
    build_fingerprint,
    sha256_file,
    validate_competencia,
)
from riotransparencia.etl.errors import EtlError, LockError, SourceError
from riotransparencia.etl.parse import parse_competencia
from riotransparencia.etl.validate import validate_or_raise
from riotransparencia.etl.versions import (
    CONJUNTOS_VERSION,
    ETL_VERSION,
    LAYOUT_VERSION,
    STAGING_SCHEMA_VERSION,
    conjuntos_fingerprint,
)

logger = logging.getLogger(__name__)

LOCK_STALE_HOURS = 6


@dataclass(frozen=True)
class CompetenciaResult:
    competencia: str
    status: str  # published | unchanged | failed
    duration_ms: int
    rows: int | None = None
    etl_run_id: str | None = None
    fingerprint: str | None = None
    duplicate_groups: int | None = None
    keys_multiple: int | None = None
    motivo: str | None = None
    avisos: tuple[str, ...] = ()


@dataclass(frozen=True)
class RunReport:
    run_id: str
    status: str
    started_at: str
    finished_at: str
    duration_ms: int
    results: tuple[CompetenciaResult, ...]
    error: str | None = None

    @property
    def published(self) -> int:
        return sum(1 for r in self.results if r.status == "published")

    @property
    def unchanged(self) -> int:
        return sum(1 for r in self.results if r.status == "unchanged")

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r.status == "failed")

    @property
    def rows_total(self) -> int:
        return sum(r.rows or 0 for r in self.results if r.status != "failed")


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _generate_run_id() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"ETL-{stamp}-{uuid.uuid4().hex[:8]}"


@contextlib.contextmanager
def etl_lock(settings: Settings, *, force: bool = False) -> Iterator[Path]:
    """Adquire o lock único do ETL (arquivo criado com ``O_EXCL``)."""
    path = settings.etl_lock_path
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(
        {"pid": os.getpid(), "started_at": _now()}, ensure_ascii=False
    ).encode("utf-8")
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        detail = "lock existente"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            detail = f"pid={data.get('pid')} iniciado_em={data.get('started_at')}"
        except (OSError, json.JSONDecodeError):
            detail = "lock ilegível"
        if not force:
            raise LockError(
                f"ETL já em execução ({detail}). Use --force-unlock apenas se "
                "tiver certeza de que não há processo ativo."
            ) from None
        logger.warning("Sobrescrevendo lock existente (%s) por --force-unlock.", detail)
        with path.open("wb") as fh:
            fh.write(payload)
    else:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def _source_origins(settings: Settings) -> set[str]:
    """Competências de backfill registradas em ``catalog_extra.json``."""
    path = settings.metadata_dir / "catalog_extra.json"
    if not path.exists():
        return set()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    origins: set[str] = set()
    for entry in payload.get("entries", []):
        competencia = str(entry.get("competencia", ""))
        if competencia:
            origins.add(competencia)
    return origins


def _registered_competencias(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT competencia FROM files WHERE sha256 IS NOT NULL ORDER BY competencia"
    ).fetchall()
    return [str(row[0]) for row in rows]


def _resolve_path(settings: Settings, stored: str) -> Path:
    path = Path(stored)
    if path.is_absolute():
        return path
    return settings.data_dir / path


def _is_unchanged(
    *,
    current: dict[str, Any] | None,
    fingerprint: str,
    fact_root: Path,
    competencia: str,
) -> bool:
    if not current:
        return False
    if current.get("build_fingerprint") != fingerprint:
        return False
    directory = run_dir(fact_root, competencia, str(current["etl_run_id"]))
    return (directory / "data.parquet").exists() and (directory / "manifest.json").exists()


def _process_competencia(
    *,
    settings: Settings,
    conn: sqlite3.Connection,
    competencia: str,
    run_id: str,
    source_origin: str,
    pointer_rows: dict[str, dict[str, Any]],
) -> CompetenciaResult:
    started = time.perf_counter()
    file_row = conn.execute(
        "SELECT * FROM files WHERE competencia = ? ORDER BY id DESC LIMIT 1",
        (competencia,),
    ).fetchone()
    if file_row is None or not file_row["sha256"] or not file_row["path"]:
        raise SourceError("competência sem arquivo registrado (sha256/path ausentes)")

    registered_sha = str(file_row["sha256"])
    raw_path = _resolve_path(settings, str(file_row["path"]))
    if not raw_path.exists():
        raise SourceError(f"arquivo registrado ausente em disco: {raw_path.name}")
    disk_sha = sha256_file(raw_path)
    if disk_sha != registered_sha:
        raise SourceError(
            "SHA-256 do arquivo em disco difere do registrado no SQLite; "
            "execute 'python -m riotransparencia.ingest update'"
        )

    fingerprint = build_fingerprint(
        competencia=competencia,
        arquivo_sha256=registered_sha,
        etl_version=ETL_VERSION,
        layout_version=LAYOUT_VERSION,
        staging_schema_version=STAGING_SCHEMA_VERSION,
        conjuntos_version=CONJUNTOS_VERSION,
        conjuntos_sha256=conjuntos_fingerprint(),
    )
    current = pointer_rows.get(competencia)
    if current and _is_unchanged(
        current=current, fingerprint=fingerprint, fact_root=settings.fact_dir,
        competencia=competencia,
    ):
        duration_ms = int((time.perf_counter() - started) * 1000)
        store.record_competencia(
            conn,
            run_id=run_id,
            competencia=competencia,
            status="unchanged",
            build_run_id=str(current["etl_run_id"]),
            fingerprint=fingerprint,
            arquivo_sha256=registered_sha,
            rows=int(current["rows"]),
            parquet_path=(
                settings.fact_dir / f"competencia={competencia}" / f"run={current['etl_run_id']}"
                / "data.parquet"
            ).relative_to(settings.data_dir).as_posix(),
            manifest_path=(
                settings.parquet_meta_dir / "manifests" / f"{current['etl_run_id']}.json"
            ).relative_to(settings.data_dir).as_posix(),
            duration_ms=duration_ms,
        )
        return CompetenciaResult(
            competencia=competencia,
            status="unchanged",
            duration_ms=duration_ms,
            rows=int(current["rows"]),
            etl_run_id=str(current["etl_run_id"]),
            fingerprint=fingerprint,
        )

    parsed = parse_competencia(
        competencia=competencia,
        raw_path=raw_path,
        sha256=registered_sha,
        staging_root=settings.staging_dir,
    )
    etl_run_id = fingerprint[:16]
    build = build_competencia(
        competencia=competencia,
        parsed=parsed,
        fact_root=settings.fact_dir,
        etl_run_id=etl_run_id,
        source_origin=source_origin,
    )
    quality = validate_or_raise(
        competencia=competencia,
        fact_path=build.parquet_path,
        staging_path=parsed.staging_path,
        expected_rows=parsed.rows,
    )
    manifest = build_manifest(
        build=build,
        parsed=parsed,
        data_dir=settings.data_dir,
        source_origin=source_origin,
        quality={
            "checks": quality["checks"],
            "duplicidade_exata": quality["duplicidade_exata"],
            "identidade_contabil": quality["identidade_contabil"],
            "aspas_literais": quality["aspas_literais"],
        },
    )
    publish_mod.publish(
        settings=settings,
        conn=conn,
        competencia=competencia,
        etl_run_id=etl_run_id,
        build_run_id=etl_run_id,
        fingerprint=fingerprint,
        arquivo_sha256=registered_sha,
        rows=build.rows,
        duplicate_groups=build.duplicate_groups,
        duplicate_extra_rows=build.duplicate_extra_rows,
        keys_multiple=build.keys_multiple,
        source_origin=source_origin,
        manifest=manifest,
        quality=quality,
        run_dir_path=build.run_dir,
        run_id=run_id,
        duration_ms=int((time.perf_counter() - started) * 1000),
    )
    (build.run_dir / ".building").unlink(missing_ok=True)

    duration_ms = int((time.perf_counter() - started) * 1000)
    return CompetenciaResult(
        competencia=competencia,
        status="published",
        duration_ms=duration_ms,
        rows=build.rows,
        etl_run_id=etl_run_id,
        fingerprint=fingerprint,
        duplicate_groups=build.duplicate_groups,
        keys_multiple=build.keys_multiple,
        avisos=parsed.warnings,
    )


def _safe_reason(exc: Exception) -> str:
    """Motivo curto para log/SQLite, sem interpolar dado de linha."""
    if isinstance(exc, EtlError):
        return f"{type(exc).__name__}: {exc}"
    return f"{type(exc).__name__} (detalhe suprimido)"


def build(
    competencias: list[str] | None = None,
    run_id: str | None = None,
    *,
    settings: Settings | None = None,
    conn: sqlite3.Connection | None = None,
    use_lock: bool = True,
    force_unlock: bool = False,
) -> RunReport:
    """Executa o build para as competências pedidas (ou todas as registradas).

    ``conn`` e ``settings`` são injetáveis para testes; em produção vêm do
    SQLite operacional e de ``get_settings()``.
    """
    settings = settings or get_settings()
    settings.ensure_dirs()
    started_at = _now()
    started = time.perf_counter()

    owns_conn = conn is None
    if conn is None:
        from riotransparencia.db.bootstrap import get_conn

        conn = get_conn()
    store.ensure_schema(conn)

    if run_id is not None:
        if store.run_exists(conn, run_id):
            raise EtlError(
                f"run-id {run_id!r} já usado; escolha outro (o histórico é imutável)"
            )
    else:
        run_id = _generate_run_id()

    requested = (
        [validate_competencia(c) for c in competencias]
        if competencias
        else _registered_competencias(conn)
    )
    if not requested:
        raise EtlError("nenhuma competência para processar (registro 'files' vazio)")

    origins = _source_origins(settings)
    publish_mod.write_conjuntos(settings)
    store.start_run(
        conn,
        run_id=run_id,
        etl_version=ETL_VERSION,
        layout_version=LAYOUT_VERSION,
        staging_schema_version=STAGING_SCHEMA_VERSION,
        conjuntos_version=CONJUNTOS_VERSION,
        total=len(requested),
    )

    lock_context = etl_lock(settings, force=force_unlock) if use_lock else contextlib.nullcontext()
    results: list[CompetenciaResult] = []
    try:
        with lock_context:
            pointer_rows = publish_mod.read_pointer(settings)
            for competencia in requested:
                origin = "fora_janela" if competencia in origins else "catalogo"
                try:
                    result = _process_competencia(
                        settings=settings,
                        conn=conn,
                        competencia=competencia,
                        run_id=run_id,
                        source_origin=origin,
                        pointer_rows=pointer_rows,
                    )
                except Exception as exc:  # noqa: BLE001 — falha isolada por competência
                    duration_ms = int((time.perf_counter() - started) * 1000)
                    motivo = _safe_reason(exc)
                    logger.error("Competência %s falhou: %s", competencia, motivo)
                    store.record_competencia(
                        conn,
                        run_id=run_id,
                        competencia=competencia,
                        status="failed",
                        motivo_falha=motivo,
                        duration_ms=duration_ms,
                    )
                    results.append(
                        CompetenciaResult(
                            competencia=competencia,
                            status="failed",
                            duration_ms=duration_ms,
                            motivo=motivo,
                        )
                    )
                    continue
                if result.status == "published":
                    pointer_rows[competencia] = {
                        "competencia": competencia,
                        "etl_run_id": result.etl_run_id,
                        "build_fingerprint": result.fingerprint,
                        "rows": result.rows,
                    }
                logger.info(
                    "Competência %s: %s (%s linhas, %d ms, run=%s)",
                    competencia,
                    result.status,
                    result.rows,
                    result.duration_ms,
                    result.etl_run_id,
                )
                results.append(result)
    except Exception as exc:
        # Lock indisponível ou falha global: fecha o run como failed.
        duration_ms = int((time.perf_counter() - started) * 1000)
        store.finish_run(
            conn,
            run_id=run_id,
            status="failed",
            ok=0,
            unchanged=0,
            failed=len(requested),
            duration_ms=duration_ms,
            error=_safe_reason(exc),
        )
        if owns_conn:
            conn.close()
        raise

    published = sum(1 for r in results if r.status == "published")
    unchanged = sum(1 for r in results if r.status == "unchanged")
    failed = sum(1 for r in results if r.status == "failed")
    status = "ok" if failed == 0 else ("failed" if published + unchanged == 0 else "partial")
    duration_ms = int((time.perf_counter() - started) * 1000)
    store.finish_run(
        conn,
        run_id=run_id,
        status=status,
        ok=published,
        unchanged=unchanged,
        failed=failed,
        duration_ms=duration_ms,
    )
    if owns_conn:
        conn.close()

    logger.info(
        "Build %s: %s — %d publicada(s), %d inalterada(s), %d falha(s) em %.1fs",
        run_id,
        status,
        published,
        unchanged,
        failed,
        duration_ms / 1000,
    )
    return RunReport(
        run_id=run_id,
        status=status,
        started_at=started_at,
        finished_at=_now(),
        duration_ms=duration_ms,
        results=tuple(results),
    )


__all__ = [
    "CompetenciaResult",
    "RunReport",
    "build",
    "etl_lock",
]
