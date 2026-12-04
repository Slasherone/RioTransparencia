"""Coleta de lixo de builds/staging (Fase 10).

Política conservadora:

- o run **publicado** no ponteiro ``_meta/competencia/data.parquet`` nunca é
  removido;
- o staging do **SHA vigente** em ``files`` nunca é removido;
- além disso, mantém os ``N`` builds/stagings mais recentes por competência;
- ``_meta/`` nunca é tocado;
- o modo padrão é ``dry_run``: só remove com ``aplicar=True``.

O objetivo é liberar espaço sem quebrar a linhagem dos builds publicados.
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import duckdb

from riotransparencia.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass
class RelatorioGC:
    """Resultado de uma execução de GC."""

    dry_run: bool
    removidos: list[str] = field(default_factory=list)
    preservados: list[str] = field(default_factory=list)
    bytes_liberados: int = 0
    avisos: list[str] = field(default_factory=list)

    def como_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "removidos": self.removidos,
            "preservados": self.preservados,
            "bytes_liberados": self.bytes_liberados,
            "avisos": self.avisos,
        }


def _tamanho(path: Path) -> int:
    try:
        return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    except OSError:
        return 0


def _publicados(settings: Settings, avisos: list[str]) -> dict[str, str]:
    ponteiro = settings.parquet_meta_dir / "competencia" / "data.parquet"
    if not ponteiro.exists():
        return {}
    try:
        conexao = duckdb.connect(database=":memory:")
        try:
            linhas = conexao.execute(
                f"SELECT competencia, etl_run_id FROM read_parquet('{ponteiro.as_posix()}')"
            ).fetchall()
        finally:
            conexao.close()
    except Exception as exc:  # noqa: BLE001 — dependência opcional
        logger.info("GC sem ponteiro publicado legível: %s", type(exc).__name__)
        avisos.append("ponteiro_publicado_ilegivel")
        return {}
    return {str(int(linha[0])): str(linha[1]) for linha in linhas}


def _staging_vigente(settings: Settings, avisos: list[str]) -> dict[str, str]:
    if not settings.db_path.exists():
        return {}
    try:
        with sqlite3.connect(f"file:{settings.db_path.as_posix()}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            linhas = conn.execute(
                "SELECT competencia, sha256 FROM files WHERE sha256 IS NOT NULL"
            ).fetchall()
    except sqlite3.Error:
        avisos.append("sqlite_files_indisponivel")
        return {}
    return {str(linha["competencia"]): str(linha["sha256"])[:8] for linha in linhas}


def _remover(path: Path, relatorio: RelatorioGC, raiz: Path) -> None:
    tamanho = _tamanho(path)
    relatorio.removidos.append(path.relative_to(raiz).as_posix())
    relatorio.bytes_liberados += tamanho
    if not relatorio.dry_run:
        shutil.rmtree(path, ignore_errors=True)


def coletar_lixo(
    settings: Settings | None = None,
    *,
    manter_builds: int = 2,
    manter_staging: int = 2,
    aplicar: bool = False,
) -> RelatorioGC:
    """Remove builds/staging antigos preservando publicação e SHA vigente."""
    settings = settings or get_settings()
    relatorio = RelatorioGC(dry_run=not aplicar)
    manter_builds = max(manter_builds, 1)
    manter_staging = max(manter_staging, 1)

    publicados = _publicados(settings, relatorio.avisos)
    staging_vigente = _staging_vigente(settings, relatorio.avisos)

    raiz = settings.data_dir
    # Builds: fact_pagamento/competencia=*/run=*
    for competencia_dir in sorted(settings.fact_dir.glob("competencia=*")):
        competencia = competencia_dir.name.split("=", 1)[-1]
        runs = sorted(
            (p for p in competencia_dir.glob("run=*") if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not runs:
            continue
        publicado = publicados.get(competencia)
        manter: set[Path] = set(runs[:manter_builds])
        for run in runs:
            if publicado and run.name.split("=", 1)[-1] == publicado:
                manter.add(run)
        for run in runs:
            relativo = run.relative_to(raiz).as_posix()
            if run in manter:
                relatorio.preservados.append(relativo)
            else:
                _remover(run, relatorio, raiz)

    # Staging: processed/staging/competencia=*/sha=*
    for competencia_dir in sorted(settings.staging_dir.glob("competencia=*")):
        competencia = competencia_dir.name.split("=", 1)[-1]
        shas = sorted(
            (p for p in competencia_dir.glob("sha=*") if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not shas:
            continue
        vigente = staging_vigente.get(competencia)
        manter: set[Path] = set(shas[:manter_staging])
        for sha_dir in shas:
            if vigente and sha_dir.name.split("=", 1)[-1] == vigente:
                manter.add(sha_dir)
        for sha_dir in shas:
            relativo = sha_dir.relative_to(raiz).as_posix()
            if sha_dir in manter:
                relatorio.preservados.append(relativo)
            else:
                _remover(sha_dir, relatorio, raiz)

    relatorio.removidos.sort()
    relatorio.preservados.sort()
    return relatorio


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GC de builds/staging do Rio Transparência")
    parser.add_argument("--manter-builds", type=int, default=2)
    parser.add_argument("--manter-staging", type=int, default=2)
    parser.add_argument("--aplicar", action="store_true", help="Remove de verdade (padrão: dry-run)")
    args = parser.parse_args(argv)
    relatorio = coletar_lixo(
        manter_builds=args.manter_builds,
        manter_staging=args.manter_staging,
        aplicar=args.aplicar,
    )
    print(json.dumps(relatorio.como_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())


__all__ = ["RelatorioGC", "coletar_lixo"]
