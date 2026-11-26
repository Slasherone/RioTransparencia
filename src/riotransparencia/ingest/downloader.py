"""Download incremental, íntegro e versionado dos CSVs oficiais.

Estratégia (verificada contra a fonte real em 2026-11):
1. ``HEAD`` para obter ``ETag``/``Last-Modified``/``Content-Length``.
2. Se o ETag (ou Last-Modified) remoto bate com o registrado e o arquivo local
   existe → nada é baixado (status ``unchanged``).
3. Caso contrário, ``GET`` condicional em stream (``If-None-Match`` /
   ``If-Modified-Since``); ``304`` → ``unchanged``.
4. Bytes gravados em ``.part`` com SHA-256 incremental; ``Content-Length`` é
   conferido ao final. Se o hash mudou em relação ao arquivo vigente, a versão
   anterior é movida para ``versions/`` (imutável) antes da substituição.
5. Cada tentativa (inclusive checks sem download) gera uma linha em
   ``download_history``; erros são registrados, nunca silenciados.

Redundância de rede: somente os domínios oficiais (validados em cada request).
"""

from __future__ import annotations

import hashlib
import logging
import os
import random
import shutil
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from riotransparencia.core.config import Settings
from riotransparencia.ingest import registry
from riotransparencia.ingest.catalog import CatalogEntry, assert_allowed_url, validate_competencia

logger = logging.getLogger(__name__)

#: Limite de segurança: arquivos acima disso não são baixados inteiros sem
#: decisão explícita do operador (proteção contra mudanças inesperadas na fonte).
DEFAULT_MAX_SIZE_BYTES = 1_073_741_824  # 1 GiB

DEFAULT_TIMEOUT = (30, 120)  # (conexão, leitura entre chunks); fonte é instável
DEFAULT_ATTEMPTS = 5
DEFAULT_BACKOFF_BASE = 2.0
CHUNK_SIZE = 1024 * 1024

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class DownloadError(RuntimeError):
    """Falha definitiva de download (após retries ou erro não recuperável)."""


class FileTooLargeError(DownloadError):
    """Arquivo remoto excede o limite configurado."""


@dataclass
class DownloadResult:
    """Resultado agregado de uma tentativa de coleta (sem dados de linha)."""

    competencia: str
    url: str
    status: str = "failed"  # downloaded|updated|unchanged|skipped_too_large|failed
    path: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    http_status: int | None = None
    bytes_downloaded: int = 0
    attempts: int = 0
    error: str | None = None
    versioned_path: str | None = None


@dataclass
class RemoteProbe:
    http_status: int | None = None
    content_length: int | None = None
    etag: str | None = None
    last_modified: str | None = None


def build_session(user_agent: str = "riotransparencia-ingest/0.1") -> requests.Session:
    """Sessão HTTP padrão para os domínios oficiais."""
    session = requests.Session()
    session.headers.update({"User-Agent": user_agent, "Accept": "*/*"})
    return session


def raw_path_for(settings: Settings, competencia: str) -> Path:
    """Caminho canônico do arquivo bruto: ``raw/<yyyy>/<mm>/ArquivoTC<YYYYMM>.csv``."""
    year, month = competencia[:4], competencia[4:]
    return settings.raw_dir / year / month / f"ArquivoTC{competencia}.csv"


def sha256_file(path: Path, chunk_size: int = CHUNK_SIZE) -> str:
    """SHA-256 de um arquivo local, em streaming."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def store_relative(settings: Settings, path: Path) -> str:
    """Forma de persistir caminhos no banco: relativos a ``data/`` quando possível."""
    try:
        return path.resolve().relative_to(settings.data_dir.resolve()).as_posix()
    except ValueError:
        return str(path)


def resolve_stored(settings: Settings, stored: str) -> Path:
    """Reconstrói o caminho absoluto a partir do valor persistido."""
    candidate = Path(stored)
    if candidate.is_absolute():
        return candidate
    return settings.data_dir / stored


def _retry_sleep(attempt: int, base: float, sleep) -> None:
    delay = base * (2 ** attempt) + random.uniform(0, base / 2)
    sleep(delay)


def probe_remote(
    session,
    url: str,
    *,
    timeout=DEFAULT_TIMEOUT,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    sleep=time.sleep,
) -> RemoteProbe | None:
    """HEAD tolerante a falhas; retorna ``None`` se o servidor não colaborar."""
    assert_allowed_url(url)
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = session.head(url, timeout=timeout, allow_redirects=True)
            if response.status_code in _RETRYABLE_STATUS:
                last_error = DownloadError(f"HEAD {response.status_code}")
                _retry_sleep(attempt, backoff_base, sleep)
                continue
            if response.status_code in (403, 405, 501):
                logger.debug("HEAD não suportado (%s) para %s; seguirei com GET.", response.status_code, url)
                return None
            length = response.headers.get("Content-Length")
            return RemoteProbe(
                http_status=response.status_code,
                content_length=int(length) if length and length.isdigit() else None,
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
            )
        except requests.RequestException as exc:
            last_error = exc
            _retry_sleep(attempt, backoff_base, sleep)
    logger.warning("HEAD falhou após %d tentativas para %s (%s); seguirei com GET.", attempts, url, last_error)
    return None


def _seeded_sha256(path: Path) -> hashlib._Hash:
    """Digest SHA-256 pré-alimentado com o conteúdo já presente em ``path``."""
    digest = hashlib.sha256()
    if path.exists():
        with path.open("rb") as fh:
            while chunk := fh.read(CHUNK_SIZE):
                digest.update(chunk)
    return digest


@dataclass
class FetchOutcome:
    """Resultado da fase de transferência de ``_download_body``."""

    kind: str  # "not_modified" | "complete"
    http_status: int
    sha256: str | None = None
    total_bytes: int = 0
    etag: str | None = None
    last_modified: str | None = None


def download_body(
    session,
    url: str,
    part_path: Path,
    *,
    max_size_bytes: int,
    timeout=DEFAULT_TIMEOUT,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    sleep=time.sleep,
    conditional_headers: dict | None = None,
    stats: dict | None = None,
) -> FetchOutcome:
    """GET em stream para ``part_path`` com retry RETOMÁVEL.

    - 1ª tentativa (sem ``.part``): envia cabeçalhos condicionais
      (``If-None-Match``/``If-Modified-Since``); ``304`` → ``not_modified``.
    - Erros de rede durante o stream (reset/read timeout — frequentes nesta
      fonte) mantêm o ``.part`` e a tentativa seguinte retoma de onde parou
      com ``Range`` + ``If-Range`` (o servidor anuncia ``Accept-Ranges:
      bytes``). Se a entidade mudou, o servidor responde ``200`` e o download
      recomeça do zero.
    - Violação de integridade (total != Content-Length) falha de imediato.
    - ``FileTooLargeError`` remove o ``.part`` e propaga.
    """
    assert_allowed_url(url)
    prior_etag: str | None = None
    prior_lm: str | None = None
    last_error: Exception | None = None
    for attempt in range(attempts):
        if stats is not None:
            stats["attempts"] = attempt + 1
        have = part_path.stat().st_size if part_path.exists() else 0
        headers: dict[str, str] = {}
        if have > 0:
            headers["Range"] = f"bytes={have}-"
            if prior_etag:
                headers["If-Range"] = prior_etag
            elif prior_lm:
                headers["If-Range"] = prior_lm
        elif conditional_headers:
            headers.update(conditional_headers)
        response = None
        try:
            response = session.get(url, headers=headers, timeout=timeout, stream=True, allow_redirects=True)
            if response.status_code in _RETRYABLE_STATUS:
                last_error = DownloadError(f"HTTP {response.status_code}")
                response.close()
                _retry_sleep(attempt, backoff_base, sleep)
                continue
            response.raise_for_status()
            if response.status_code == 304:
                response.close()
                return FetchOutcome(
                    kind="not_modified",
                    http_status=304,
                    etag=response.headers.get("ETag"),
                    last_modified=response.headers.get("Last-Modified"),
                )
            prior_etag = response.headers.get("ETag") or prior_etag
            prior_lm = response.headers.get("Last-Modified") or prior_lm

            remote_length = response.headers.get("Content-Length")
            remote_length = int(remote_length) if remote_length and remote_length.isdigit() else None
            resuming = response.status_code == 206 and have > 0
            base = have if resuming else 0
            if not resuming:
                have = 0
            if remote_length is not None and base + remote_length > max_size_bytes:
                raise FileTooLargeError(
                    f"Tamanho total anunciado ({base + remote_length}) excede o limite {max_size_bytes}"
                )

            part_path.parent.mkdir(parents=True, exist_ok=True)
            digest = _seeded_sha256(part_path) if resuming else hashlib.sha256()
            written = base
            with part_path.open("ab" if resuming else "wb") as fh:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_size_bytes:
                        raise FileTooLargeError(
                            f"Download excedeu o limite {max_size_bytes} durante o stream"
                        )
                    fh.write(chunk)
                    digest.update(chunk)
            if remote_length is not None and written != base + remote_length:
                raise DownloadError(
                    f"Tamanho recebido ({written}) != Content-Length esperado ({base + remote_length})"
                )
            http_status = response.status_code
            response.close()
            return FetchOutcome(
                kind="complete",
                http_status=http_status,
                sha256=digest.hexdigest(),
                total_bytes=written,
                etag=prior_etag,
                last_modified=prior_lm,
            )
        except FileTooLargeError:
            if response is not None:
                response.close()
            part_path.unlink(missing_ok=True)
            raise
        except requests.RequestException as exc:
            last_error = exc
            if response is not None:
                response.close()
            if isinstance(exc, requests.HTTPError):
                part_path.unlink(missing_ok=True)
                status = exc.response.status_code if exc.response is not None else None
                raise DownloadError(f"HTTP error em {url}: {status}") from exc
            logger.warning(
                "Stream interrompido na tentativa %d/%d (%s); %s",
                attempt + 1, attempts, type(exc).__name__,
                "retomando via Range" if part_path.exists() else "recomeçando",
            )
            _retry_sleep(attempt, backoff_base, sleep)
    part_path.unlink(missing_ok=True)
    raise DownloadError(f"Falha após {attempts} tentativas em {url}: {type(last_error).__name__}") from last_error


def _archive_version(target: Path, old_sha256: str | None, collected_at: str | None) -> Path:
    """Move o arquivo vigente para ``versions/`` preservando-o imutável."""
    versions_dir = target.parent / "versions"
    versions_dir.mkdir(parents=True, exist_ok=True)
    stamp = (collected_at or registry.utcnow_iso()).replace("-", "").replace(":", "").replace("+0000", "Z")
    sha8 = (old_sha256 or "semhash")[:8]
    candidate = versions_dir / f"{target.stem}.{sha8}.{stamp}{target.suffix}"
    counter = 1
    while candidate.exists():
        candidate = versions_dir / f"{target.stem}.{sha8}.{stamp}-{counter}{target.suffix}"
        counter += 1
    shutil.move(str(target), str(candidate))
    return candidate


def download_one(
    conn: sqlite3.Connection,
    entry: CatalogEntry,
    settings: Settings,
    session,
    *,
    max_size_bytes: int = DEFAULT_MAX_SIZE_BYTES,
    force: bool = False,
    timeout=DEFAULT_TIMEOUT,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    sleep=time.sleep,
) -> DownloadResult:
    """Baixa (ou verifica) um único arquivo do catálogo.

    Erros de rede/conteúdo viram ``DownloadResult.status='failed'`` + linha em
    ``download_history`` (nunca lança). Violações de guarda (domínio fora da
    lista oficial, competência inválida) lançam ``ValueError`` — são erros de
    programação/dados que devem interromper a execução.
    """
    url = assert_allowed_url(entry.url)
    if not validate_competencia(entry.competencia):
        raise ValueError(f"Competência inválida: {entry.competencia!r}")
    target = raw_path_for(settings, entry.competencia)
    result = DownloadResult(competencia=entry.competencia, url=url)

    file_id = registry.upsert_file(conn, url=url, competencia=entry.competencia)
    existing = registry.get_file_by_id(conn, file_id)
    history_id = registry.start_history(conn, file_id)

    stored_sha = existing["sha256"] if existing else None
    stored_etag = existing["etag"] if existing else None
    stored_lm = existing["last_modified"] if existing else None
    stored_path = resolve_stored(settings, existing["path"]) if existing and existing["path"] else None
    have_local = bool(stored_sha and stored_path and stored_path.exists())

    part_path = target.with_name(target.name + ".part")
    try:
        probe_kwargs = {
            "timeout": timeout,
            "attempts": attempts,
            "backoff_base": backoff_base,
            "sleep": sleep,
        }
        probe = None if force else probe_remote(session, url, **probe_kwargs)
        if probe is not None:
            result.http_status = probe.http_status
            if probe.content_length is not None and probe.content_length > max_size_bytes:
                raise FileTooLargeError(
                    f"Content-Length {probe.content_length} excede o limite {max_size_bytes}"
                )
            if have_local and probe.etag and stored_etag and probe.etag == stored_etag:
                return _finish_unchanged(
                    conn, settings, result, file_id, history_id, target, stored_sha,
                    etag=probe.etag, last_modified=probe.last_modified,
                )
            if have_local and probe.last_modified and stored_lm and probe.last_modified == stored_lm:
                return _finish_unchanged(
                    conn, settings, result, file_id, history_id, target, stored_sha,
                    etag=probe.etag or stored_etag, last_modified=probe.last_modified,
                )

        conditional: dict[str, str] = {}
        if have_local and not force:
            if stored_etag:
                conditional["If-None-Match"] = stored_etag
            if stored_lm:
                conditional["If-Modified-Since"] = stored_lm

        part_path.unlink(missing_ok=True)  # resíduo de execução anterior interrompida
        get_stats: dict = {}
        outcome = download_body(
            session, url, part_path,
            max_size_bytes=max_size_bytes, timeout=timeout, attempts=attempts,
            backoff_base=backoff_base, sleep=sleep,
            conditional_headers=conditional or None, stats=get_stats,
        )
        result.attempts = int(get_stats.get("attempts", 1))
        result.http_status = outcome.http_status
        if outcome.kind == "not_modified":
            return _finish_unchanged(
                conn, settings, result, file_id, history_id, target, stored_sha,
                etag=outcome.etag or stored_etag,
                last_modified=outcome.last_modified or stored_lm,
            )

        new_sha = outcome.sha256
        downloaded = outcome.total_bytes
        new_etag = outcome.etag
        new_lm = outcome.last_modified
        result.bytes_downloaded = downloaded
        collected_at = registry.utcnow_iso()

        if have_local and stored_sha == new_sha:
            os.replace(part_path, target)  # bytes idênticos; substituição inofensiva
            status = "unchanged"
        elif have_local:
            versioned = _archive_version(target, stored_sha, existing["collected_at"])
            result.versioned_path = store_relative(settings, versioned)
            os.replace(part_path, target)
            status = "updated"
            logger.warning(
                "Arquivo da competência %s MUDOU na fonte: sha %s.. -> %s.. (versão anterior em %s)",
                entry.competencia, (stored_sha or "")[:8], new_sha[:8], versioned.name,
            )
        else:
            os.replace(part_path, target)
            status = "downloaded"
            logger.info(
                "Competência %s baixada: %d bytes, sha256 %s..",
                entry.competencia, downloaded, new_sha[:8],
            )

        registry.mark_file_collected(
            conn, file_id,
            status=status,
            path=store_relative(settings, target),
            sha256=new_sha,
            size_bytes=downloaded,
            collected_at=collected_at,
            etag=new_etag,
            last_modified=new_lm,
        )
        registry.finish_history(
            conn, history_id,
            http_status=result.http_status, bytes_downloaded=downloaded,
        )
        result.status = status
        result.path = store_relative(settings, target)
        result.sha256 = new_sha
        result.size_bytes = downloaded
        return result

    except FileTooLargeError as exc:
        return _finish_failure(
            conn, result, file_id, history_id, part_path,
            status="skipped_too_large", error=str(exc),
        )
    except Exception as exc:
        logger.exception("Falha ao coletar competência %s", entry.competencia)
        return _finish_failure(
            conn, result, file_id, history_id, part_path,
            status="failed", error=f"{type(exc).__name__}: {exc}",
        )


def _finish_unchanged(
    conn, settings, result: DownloadResult, file_id: int, history_id: int,
    target: Path, stored_sha: str | None, *, etag: str | None, last_modified: str | None,
) -> DownloadResult:
    registry.mark_file_collected(
        conn, file_id, status="unchanged", etag=etag, last_modified=last_modified,
    )
    registry.finish_history(conn, history_id, http_status=result.http_status, bytes_downloaded=0)
    result.status = "unchanged"
    result.path = store_relative(settings, target) if target.exists() else None
    result.sha256 = stored_sha
    logger.info("Competência %s inalterada na fonte (check sem download).", result.competencia)
    return result


def _finish_failure(
    conn, result: DownloadResult, file_id: int, history_id: int, part_path: Path,
    *, status: str, error: str,
) -> DownloadResult:
    part_path.unlink(missing_ok=True)
    registry.mark_file_collected(conn, file_id, status=status)
    registry.finish_history(
        conn, history_id, http_status=result.http_status,
        bytes_downloaded=result.bytes_downloaded, error=error,
    )
    result.status = status
    result.error = error
    return result


def update_competencias(
    conn: sqlite3.Connection,
    entries: list[CatalogEntry],
    settings: Settings,
    session,
    *,
    competencias: list[str] | None = None,
    max_size_bytes: int = DEFAULT_MAX_SIZE_BYTES,
    attempts: int = DEFAULT_ATTEMPTS,
    force: bool = False,
    sleep=time.sleep,
) -> list[DownloadResult]:
    """Coleta incremental de um subconjunto (ou de todos) os arquivos do catálogo."""
    by_competencia = {e.competencia: e for e in entries}
    selected = competencias if competencias else sorted(by_competencia)
    results: list[DownloadResult] = []
    for competencia in selected:
        entry = by_competencia.get(competencia)
        if entry is None:
            logger.warning("Competência %s não consta no catálogo atual; ignorando.", competencia)
            results.append(
                DownloadResult(
                    competencia=competencia, url="",
                    status="failed", error="competencia ausente do catalogo",
                )
            )
            continue
        results.append(
            download_one(
                conn, entry, settings, session,
                max_size_bytes=max_size_bytes, attempts=attempts, force=force, sleep=sleep,
            )
        )
    return results


__all__ = [
    "CHUNK_SIZE",
    "DEFAULT_MAX_SIZE_BYTES",
    "DownloadError",
    "DownloadResult",
    "FetchOutcome",
    "FileTooLargeError",
    "build_session",
    "download_body",
    "download_one",
    "probe_remote",
    "raw_path_for",
    "resolve_stored",
    "sha256_file",
    "store_relative",
    "update_competencias",
]
