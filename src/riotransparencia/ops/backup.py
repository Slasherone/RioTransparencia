"""Backup e restauração do estado operacional local (Fase 10).

O backup é um diretório versionado em ``data/backups/`` contendo:

- cópia consistente do SQLite operacional (via API ``backup`` do sqlite3);
- ``metadata/`` (catálogos, inspeções, IPCA, handoffs);
- ``parquet/_meta/`` (ponteiros, manifestos e conjuntos versionados);
- ``reports/`` e ``documents/`` (trabalho humano referenciado);
- ``manifest.json`` com contagens, tamanhos e SHA-256 dos arquivos.

O bruto (``raw/``) é imutável e **não** entra por padrão; pode ser incluído com
``incluir_raw=True``. Logs e ``tmp/`` nunca entram.

A restauração **nunca** sobrescreve a base viva: por padrão grava em
``data/restore_<timestamp>`` e valida o SQLite com ``PRAGMA integrity_check``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import shutil
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from riotransparencia import APP_VERSION
from riotransparencia.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

MANIFEST = "manifest.json"
DB_NAME = "operacional.sqlite3"
DIRETORIOS = ("metadata", "reports", "documents")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def _copiar_arvore(origem: Path, destino: Path) -> tuple[int, int]:
    if not origem.exists():
        return 0, 0
    arquivos = 0
    tamanho = 0
    for caminho in origem.rglob("*"):
        if not caminho.is_file():
            continue
        relativo = caminho.relative_to(origem)
        alvo = destino / relativo
        alvo.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(caminho, alvo)
        arquivos += 1
        tamanho += caminho.stat().st_size
    return arquivos, tamanho


def _copiar_sqlite(origem: Path, destino: Path) -> dict[str, Any] | None:
    if not origem.exists():
        return None
    destino.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(origem) as fonte, sqlite3.connect(destino) as alvo:
        fonte.backup(alvo)
        alvo.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    return {
        "arquivo": destino.name,
        "tamanho_bytes": destino.stat().st_size,
        "sha256": _sha256(destino),
    }


def criar_backup(
    settings: Settings | None = None,
    *,
    destino: Path | None = None,
    incluir_raw: bool = False,
) -> Path:
    """Cria um backup e devolve o diretório gerado."""
    settings = settings or get_settings()
    settings.ensure_dirs()
    carimbo = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destino = destino or (settings.backups_dir / f"backup_{carimbo}")
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise FileExistsError(f"diretório de backup já existe e não está vazio: {destino}")
    destino.mkdir(parents=True, exist_ok=True)

    manifesto: dict[str, Any] = {
        "aplicacao": f"Rio Transparência {APP_VERSION}",
        "criado_em": datetime.now(UTC).isoformat(),
        "data_dir": str(settings.data_dir),
        "incluir_raw": bool(incluir_raw),
        "sqlite": None,
        "diretorios": {},
    }

    manifesto["sqlite"] = _copiar_sqlite(settings.db_path, destino / DB_NAME)

    for nome in DIRETORIOS:
        arquivos, tamanho = _copiar_arvore(settings.data_dir / nome, destino / nome)
        manifesto["diretorios"][nome] = {
            "arquivos": arquivos,
            "tamanho_bytes": tamanho,
        }

    meta_parquet = settings.parquet_meta_dir
    arquivos, tamanho = _copiar_arvore(meta_parquet, destino / "parquet_meta")
    manifesto["diretorios"]["parquet_meta"] = {
        "arquivos": arquivos,
        "tamanho_bytes": tamanho,
    }

    if incluir_raw:
        arquivos, tamanho = _copiar_arvore(settings.raw_dir, destino / "raw")
        manifesto["diretorios"]["raw"] = {
            "arquivos": arquivos,
            "tamanho_bytes": tamanho,
        }
        manifesto["raw_sha256"] = "nao_calculado_por_volume"

    # Hash dos arquivos pequenos (tudo exceto raw), para verificação na restauração.
    hashes: dict[str, str] = {}
    for caminho in sorted(destino.rglob("*")):
        if not caminho.is_file() or caminho.name == MANIFEST:
            continue
        if "raw" in caminho.relative_to(destino).parts:
            continue
        hashes[caminho.relative_to(destino).as_posix()] = _sha256(caminho)
    manifesto["hashes"] = hashes

    (destino / MANIFEST).write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    logger.info("Backup criado em %s", destino)
    return destino


def verificar_backup(diretorio: Path) -> dict[str, Any]:
    """Valida manifesto, hashes e integridade do SQLite do backup."""
    diretorio = Path(diretorio)
    manifesto_path = diretorio / MANIFEST
    if not manifesto_path.is_file():
        raise FileNotFoundError(f"manifesto ausente: {manifesto_path}")
    manifesto = json.loads(manifesto_path.read_text(encoding="utf-8"))
    problemas: list[str] = []
    for relativo, esperado in (manifesto.get("hashes") or {}).items():
        caminho = diretorio / relativo
        if not caminho.is_file():
            problemas.append(f"ausente: {relativo}")
            continue
        if _sha256(caminho) != esperado:
            problemas.append(f"hash divergente: {relativo}")
    sqlite_info = manifesto.get("sqlite")
    if sqlite_info:
        caminho = diretorio / sqlite_info["arquivo"]
        if not caminho.is_file():
            problemas.append(f"sqlite ausente: {sqlite_info['arquivo']}")
        else:
            with sqlite3.connect(caminho) as conn:
                resultado = conn.execute("PRAGMA integrity_check").fetchone()
            if not resultado or str(resultado[0]).lower() != "ok":
                problemas.append("sqlite integrity_check falhou")
    return {
        "ok": not problemas,
        "problemas": problemas,
        "manifesto": manifesto,
        "diretorio": str(diretorio),
    }


def restaurar_backup(
    settings: Settings | None = None,
    *,
    backup: Path,
    destino: Path | None = None,
) -> Path:
    """Restaura um backup em um diretório novo, sem tocar na base viva."""
    settings = settings or get_settings()
    backup = Path(backup)
    verificacao = verificar_backup(backup)
    if not verificacao["ok"]:
        raise ValueError("backup inválido: " + "; ".join(verificacao["problemas"]))

    carimbo = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    destino = Path(destino) if destino else (settings.data_dir / f"restore_{carimbo}")
    if destino.exists() and any(destino.iterdir()):
        raise FileExistsError(f"diretório de restauração já existe e não está vazio: {destino}")
    destino.mkdir(parents=True, exist_ok=True)

    sqlite_info = verificacao["manifesto"].get("sqlite")
    if sqlite_info:
        shutil.copy2(backup / sqlite_info["arquivo"], destino / DB_NAME)
    for nome in DIRETORIOS:
        _copiar_arvore(backup / nome, destino / nome)
    _copiar_arvore(backup / "parquet_meta", destino / "parquet" / "_meta")
    if (backup / "raw").exists():
        _copiar_arvore(backup / "raw", destino / "raw")
    shutil.copy2(backup / MANIFEST, destino / f"restore_{MANIFEST}")
    logger.info("Backup restaurado em %s", destino)
    return destino


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Backup e restauração do Rio Transparência")
    sub = parser.add_subparsers(dest="comando", required=True)

    criar = sub.add_parser("criar", help="Cria um backup")
    criar.add_argument("--destino", type=Path, default=None)
    criar.add_argument("--incluir-raw", action="store_true")

    verificar = sub.add_parser("verificar", help="Verifica um backup")
    verificar.add_argument("backup", type=Path)

    restaurar = sub.add_parser("restaurar", help="Restaura um backup em diretório novo")
    restaurar.add_argument("backup", type=Path)
    restaurar.add_argument("--destino", type=Path, default=None)

    args = parser.parse_args(argv)
    try:
        if args.comando == "criar":
            caminho = criar_backup(destino=args.destino, incluir_raw=args.incluir_raw)
            print(f"Backup criado: {caminho}")
            return 0
        if args.comando == "verificar":
            resultado = verificar_backup(args.backup)
            print(json.dumps(resultado, ensure_ascii=False, indent=2))
            return 0 if resultado["ok"] else 1
        if args.comando == "restaurar":
            caminho = restaurar_backup(backup=args.backup, destino=args.destino)
            print(f"Backup restaurado em: {caminho}")
            return 0
    except (FileNotFoundError, FileExistsError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(_main())


__all__ = [
    "MANIFEST",
    "criar_backup",
    "restaurar_backup",
    "verificar_backup",
]
