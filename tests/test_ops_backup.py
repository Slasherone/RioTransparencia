"""Fase 10 — backup, verificação e restauração em diretório isolado."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from riotransparencia.core.config import Settings
from riotransparencia.ops.backup import (
    criar_backup,
    restaurar_backup,
    verificar_backup,
)


def _base(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    with sqlite3.connect(settings.db_path) as conn:
        conn.execute("CREATE TABLE exemplo (id INTEGER PRIMARY KEY, nome TEXT)")
        conn.execute("INSERT INTO exemplo (nome) VALUES ('sintetico')")
        conn.commit()
    (settings.metadata_dir / "inspection_202601.json").write_text(
        json.dumps({"rows": 10}), encoding="utf-8"
    )
    (settings.parquet_meta_dir / "competencia").mkdir(parents=True, exist_ok=True)
    (settings.parquet_meta_dir / "competencia" / "data.parquet").write_bytes(b"meta")
    (settings.reports_dir / "dossie.html").write_text("<html>ok</html>", encoding="utf-8")
    (settings.raw_dir / "2026" / "01").mkdir(parents=True, exist_ok=True)
    (settings.raw_dir / "2026" / "01" / "ArquivoTC202601.csv").write_text(
        "conteudo", encoding="utf-8"
    )
    (settings.logs_dir / "app.log").write_text("log", encoding="utf-8")
    return settings


def test_backup_e_restauracao(tmp_path: Path):
    settings = _base(tmp_path)
    backup = criar_backup(settings)
    assert (backup / "manifest.json").is_file()
    assert (backup / "operacional.sqlite3").is_file()
    assert (backup / "metadata" / "inspection_202601.json").is_file()
    assert (backup / "parquet_meta" / "competencia" / "data.parquet").is_file()
    assert (backup / "reports" / "dossie.html").is_file()
    assert not (backup / "raw").exists(), "raw não entra por padrão"
    assert not (backup / "logs").exists()

    verificacao = verificar_backup(backup)
    assert verificacao["ok"] is True

    destino = tmp_path / "restore"
    restaurado = restaurar_backup(settings, backup=backup, destino=destino)
    assert restaurado == destino
    with sqlite3.connect(destino / "operacional.sqlite3") as conn:
        linha = conn.execute("SELECT nome FROM exemplo").fetchone()
    assert linha == ("sintetico",)
    assert (destino / "metadata" / "inspection_202601.json").is_file()
    assert (destino / "parquet" / "_meta" / "competencia" / "data.parquet").is_file()
    assert not (destino / "raw").exists()


def test_backup_com_raw_opcional(tmp_path: Path):
    settings = _base(tmp_path)
    backup = criar_backup(settings, incluir_raw=True)
    assert (backup / "raw" / "2026" / "01" / "ArquivoTC202601.csv").is_file()
    destino = tmp_path / "restore_raw"
    restaurar_backup(settings, backup=backup, destino=destino)
    assert (destino / "raw" / "2026" / "01" / "ArquivoTC202601.csv").is_file()


def test_backup_detecta_corrupcao(tmp_path: Path):
    settings = _base(tmp_path)
    backup = criar_backup(settings)
    (backup / "metadata" / "inspection_202601.json").write_text("{}", encoding="utf-8")
    verificacao = verificar_backup(backup)
    assert verificacao["ok"] is False
    assert any("hash divergente" in problema for problema in verificacao["problemas"])


def test_backup_nao_sobrescreve_diretorio_nao_vazio(tmp_path: Path):
    settings = _base(tmp_path)
    backup = criar_backup(settings)
    destino = tmp_path / "ocupado"
    destino.mkdir()
    (destino / "x").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError):
        criar_backup(settings, destino=destino)
    with pytest.raises(FileExistsError):
        restaurar_backup(settings, backup=backup, destino=destino)
    with pytest.raises(FileNotFoundError):
        restaurar_backup(settings, backup=tmp_path / "nao-existe", destino=tmp_path / "novo")
