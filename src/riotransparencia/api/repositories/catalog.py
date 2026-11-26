"""Leitura dos catálogos da fonte para determinar a origem de cada competência.

``catalog_latest.json`` (janela oficial) e ``catalog_extra.json`` (backfill
fora da janela, ``origin=direct-probe``) são metadados públicos; a leitura é
somente local e tolerante a ausência/corrupção.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_TTL_PADRAO = 5.0
_CATALOGO = "catalog_latest.json"
_EXTRA = "catalog_extra.json"


@dataclass(frozen=True)
class CatalogoSnapshot:
    """Competências oficiais e de backfill conhecidas."""

    oficial: dict[str, str] = field(default_factory=dict)
    extra: dict[str, str] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()


class CatalogRepository:
    """Catálogos em cache por TTL e mtime."""

    def __init__(self, metadata_dir: Path, *, ttl_seconds: float = _TTL_PADRAO) -> None:
        self._dir = metadata_dir
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._snapshot: CatalogoSnapshot | None = None
        self._construido_em = 0.0
        #: nome -> (mtime_ns, size, map)
        self._cache: dict[str, tuple[int, int, dict[str, str]]] = {}

    def snapshot(self) -> CatalogoSnapshot:
        with self._lock:
            agora = time.monotonic()
            if self._snapshot is not None and (agora - self._construido_em) < self._ttl:
                return self._snapshot

            avisos: list[str] = []
            oficial, aviso = self._ler(_CATALOGO, "catalogo")
            if aviso:
                avisos.append(aviso)
            extra, aviso = self._ler(_EXTRA, "catalogo_extra")
            if aviso:
                avisos.append(aviso)

            self._snapshot = CatalogoSnapshot(
                oficial=oficial, extra=extra, avisos=tuple(sorted(set(avisos)))
            )
            self._construido_em = agora
            return self._snapshot

    def _ler(self, nome: str, codigo: str) -> tuple[dict[str, str], str | None]:
        caminho = self._dir / nome
        if not caminho.exists():
            return {}, f"{codigo}_ausente"
        try:
            stat = caminho.stat()
        except OSError:
            return {}, f"{codigo}_ilegivel"

        em_cache = self._cache.get(nome)
        if em_cache is not None and em_cache[0] == stat.st_mtime_ns and em_cache[1] == stat.st_size:
            return dict(em_cache[2]), None

        try:
            conteudo: Any = json.loads(caminho.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            self._cache.pop(nome, None)
            return {}, f"{codigo}_corrompido"

        if not isinstance(conteudo, dict):
            self._cache.pop(nome, None)
            return {}, f"{codigo}_corrompido"

        entradas = conteudo.get("entries")
        if not isinstance(entradas, list):
            self._cache.pop(nome, None)
            return {}, f"{codigo}_corrompido"

        mapa: dict[str, str] = {}
        for entrada in entradas:
            if not isinstance(entrada, dict):
                continue
            competencia = entrada.get("competencia")
            if not isinstance(competencia, str) or not competencia.isdigit():
                continue
            url = entrada.get("url")
            mapa[competencia] = url if isinstance(url, str) else ""

        self._cache[nome] = (stat.st_mtime_ns, stat.st_size, mapa)
        return dict(mapa), None
