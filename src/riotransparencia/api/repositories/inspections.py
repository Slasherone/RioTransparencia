"""Leitura dos relatórios ``inspection_<YYYYMM>.json`` com cache leve.

Os relatórios contêm apenas metadados agregados (schema, contagens, taxas de
nulo, duplicidades, checagens de integridade e notas). Nenhuma linha da folha
é lida ou exposta.

Cache:
- TTL curto (padrão 5 s) evita varrer os 70 arquivos a cada requisição;
- dentro do TTL, nada é lido;
- ao expirar, cada arquivo é comparado por ``mtime_ns`` e tamanho: só é
  reparseado se mudou (invalidação por mtime).
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_PADRAO_INSPECAO = re.compile(r"^inspection_(\d{6})\.json$")
_TTL_PADRAO = 5.0


@dataclass(frozen=True)
class InspecaoSnapshot:
    """Fotografia consistente das inspeções disponíveis em disco."""

    registros: dict[str, dict[str, Any]] = field(default_factory=dict)
    competencias: tuple[str, ...] = ()
    falhas: dict[str, str] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()

    def avisos_da_competencia(self, competencia: str) -> list[str]:
        """Avisos de arquivo ausente/corrompido específicos da competência."""
        if competencia in self.falhas:
            return [f"inspecao_corrompida:{competencia}"]
        if competencia not in self.registros:
            return [f"inspecao_ausente:{competencia}"]
        return []


class InspectionRepository:
    """Carrega e cacheia as inspeções; nunca levanta exceção para a rota."""

    def __init__(self, metadata_dir: Path, *, ttl_seconds: float = _TTL_PADRAO) -> None:
        self._dir = metadata_dir
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._snapshot: InspecaoSnapshot | None = None
        self._construido_em = 0.0
        #: comp -> (mtime_ns, size, json)
        self._cache: dict[str, tuple[int, int, dict[str, Any]]] = {}

    def snapshot(self) -> InspecaoSnapshot:
        """Retorna a fotografia em cache (TTL) ou reconstrói por mtime."""
        with self._lock:
            agora = time.monotonic()
            if self._snapshot is not None and (agora - self._construido_em) < self._ttl:
                return self._snapshot
            self._snapshot = self._reconstruir()
            self._construido_em = agora
            return self._snapshot

    def _reconstruir(self) -> InspecaoSnapshot:
        registros: dict[str, dict[str, Any]] = {}
        competencias: list[str] = []
        falhas: dict[str, str] = {}
        avisos: list[str] = []

        if not self._dir.exists():
            return InspecaoSnapshot(avisos=("metadados_ausentes",))

        try:
            arquivos = sorted(self._dir.iterdir())
        except OSError:
            logger.warning("Diretório de metadados ilegível.")
            return InspecaoSnapshot(avisos=("metadados_ilegiveis",))

        for caminho in arquivos:
            if not caminho.is_file():
                continue
            casamento = _PADRAO_INSPECAO.match(caminho.name)
            if casamento is None:
                continue
            competencia = casamento.group(1)
            competencias.append(competencia)

            try:
                stat = caminho.stat()
            except OSError:
                falhas[competencia] = "ilegivel"
                avisos.append(f"inspecao_ilegivel:{competencia}")
                continue

            em_cache = self._cache.get(competencia)
            if (
                em_cache is not None
                and em_cache[0] == stat.st_mtime_ns
                and em_cache[1] == stat.st_size
            ):
                registros[competencia] = em_cache[2]
                continue

            try:
                conteudo = json.loads(caminho.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                falhas[competencia] = "corrompida"
                self._cache.pop(competencia, None)
                avisos.append(f"inspecao_corrompida:{competencia}")
                continue
            if not isinstance(conteudo, dict):
                falhas[competencia] = "corrompida"
                self._cache.pop(competencia, None)
                avisos.append(f"inspecao_corrompida:{competencia}")
                continue

            self._cache[competencia] = (stat.st_mtime_ns, stat.st_size, conteudo)
            registros[competencia] = conteudo

        # Remove do cache competências cujo arquivo desapareceu.
        for competencia in tuple(self._cache):
            if competencia not in registros:
                self._cache.pop(competencia, None)

        return InspecaoSnapshot(
            registros=registros,
            competencias=tuple(sorted(competencias)),
            falhas=falhas,
            avisos=tuple(sorted(set(avisos))),
        )
