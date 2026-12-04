"""Fase 10 â€” GC de builds/staging preserva publicaÃ§Ã£o e SHA vigente."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import polars as pl

from riotransparencia.core.config import Settings
from riotransparencia.ops.gc import coletar_lixo


def _mtime(path: Path, valor: int) -> None:
    os.utime(path, (valor, valor))


def _base(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    # Builds: old e new; o ponteiro publicado aponta para new.
    for run, quando in (("old", 1_700_000_000), ("new", 1_700_000_100)):
        pasta = settings.fact_dir / "competencia=202601" / f"run={run}"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "manifest.json").write_text("{}", encoding="utf-8")
        (pasta / "data.parquet").write_bytes(b"x" * 100)
        _mtime(pasta, quando)
    (settings.parquet_meta_dir / "competencia").mkdir(parents=True, exist_ok=True)
    pl.DataFrame(
        {"competencia": [202601], "etl_run_id": ["new"]}
    ).write_parquet(settings.parquet_meta_dir / "competencia" / "data.parquet")
    # Staging: antigo (cccc), vigente (aaaa) e mais recente (bbbb).
    for sha, quando in (
        ("cccccccc", 1_699_999_900),
        ("aaaaaaaa", 1_700_000_000),
        ("bbbbbbbb", 1_700_000_100),
    ):
        pasta = settings.staging_dir / "competencia=202601" / f"sha={sha}"
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "registros.parquet").write_bytes(b"y" * 50)
        _mtime(pasta, quando)
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute("CREATE TABLE files (competencia TEXT, sha256 TEXT)")
        conn.execute(
            "INSERT INTO files (competencia, sha256) VALUES (?, ?)",
            ("202601", "aaaaaaaa" + "0" * 56),
        )
        conn.commit()
    return settings


def test_gc_dry_run_nao_remove(tmp_path: Path):
    settings = _base(tmp_path)
    relatorio = coletar_lixo(settings, manter_builds=1, manter_staging=1, aplicar=False)
    assert relatorio.dry_run is True
    assert "processed/staging/competencia=202601/sha=cccccccc" in relatorio.removidos
    assert (settings.staging_dir / "competencia=202601" / "sha=cccccccc").is_dir()
    assert (settings.staging_dir / "competencia=202601" / "sha=bbbbbbbb").is_dir()
    assert (settings.staging_dir / "competencia=202601" / "sha=aaaaaaaa").is_dir()
    assert (settings.fact_dir / "competencia=202601" / "run=old").is_dir()


def test_gc_preserva_publicado_e_vigente(tmp_path: Path):
    settings = _base(tmp_path)
    relatorio = coletar_lixo(settings, manter_builds=1, manter_staging=1, aplicar=True)
    # old Ã© mais antigo que new; new fica (publicado e mais recente).
    assert not (settings.fact_dir / "competencia=202601" / "run=old").exists()
    assert (settings.fact_dir / "competencia=202601" / "run=new").exists()
    # bbbb fica por ser o mais recente; aaaa fica por ser o SHA vigente em
    # files; cccc Ã© removido.
    assert (settings.staging_dir / "competencia=202601" / "sha=aaaaaaaa").is_dir()
    assert (settings.staging_dir / "competencia=202601" / "sha=bbbbbbbb").is_dir()
    assert not (settings.staging_dir / "competencia=202601" / "sha=cccccccc").exists()
    assert (settings.parquet_meta_dir / "competencia" / "data.parquet").is_file()
    assert relatorio.bytes_liberados > 0
    assert relatorio.dry_run is False

