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
import re
import shutil
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from inspect import signature
from pathlib import Path
from urllib.parse import urljoin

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

#: Concorrência padrão do CLI. Medição real em 2026-11-26 (ver relatório):
#: 1 conexão ~2,5 MB/s; 4 conexões ~3,3–4,1 MB/s (1,6×); 8 conexões não ganha.
DEFAULT_CONCURRENCY = 4
MAX_CONCURRENCY = 8

#: Faixas menores que isso não compensam o custo de abrir conexão.
MIN_RANGE_BYTES = 1024 * 1024

#: Redirecionamentos nunca seguidos às cegas: cada ``Location`` é validado
#: contra a allowlist antes de nova requisição (ver ``_follow_redirects``).
_REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 5

#: Primeira linha lida para validar que o corpo parece CSV (sniff).
_HEADER_SNIFF_BYTES = 64 * 1024

_CONTENT_RANGE_RE = re.compile(r"bytes\s+(\d+)-(\d+)/(\d+|\*)")

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


class DownloadError(RuntimeError):
    """Falha definitiva de download (após retries ou erro não recuperável)."""


class FileTooLargeError(DownloadError):
    """Arquivo remoto excede o limite configurado."""


class RangeNotSupported(DownloadError):
    """O servidor devolveu ``200`` para uma requisição ``Range``.

    Não é falha do arquivo: sinaliza que o download deve recair para o modo
    sequencial (o corpo de um ``200`` é o arquivo inteiro, não a faixa).
    """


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
    transfer_mode: str | None = None  # sequential|ranges|sequential-fallback|check
    note: str | None = None
    partial_bytes: int = 0  # bytes recebidos mesmo em caso de falha


@dataclass
class RemoteProbe:
    http_status: int | None = None
    content_length: int | None = None
    etag: str | None = None
    last_modified: str | None = None


def build_session(user_agent: str = "riotransparencia-ingest/0.1") -> requests.Session:
    """Sessão HTTP padrão para os domínios oficiais.

    ``Accept-Encoding: identity`` evita compressão transparente: os bytes
    recebidos precisam bater com o ``Content-Length`` e com o SHA-256 do arquivo.
    """
    session = requests.Session()
    session.headers.update(
        {"User-Agent": user_agent, "Accept": "*/*", "Accept-Encoding": "identity"}
    )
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
            response = _follow_redirects(session.head, url, timeout=timeout)
            if response.status_code in _RETRYABLE_STATUS:
                last_error = DownloadError(f"HEAD {response.status_code}")
                response.close()
                _retry_sleep(attempt, backoff_base, sleep)
                continue
            if response.status_code in (403, 405, 501):
                logger.debug("HEAD não suportado (%s) para %s; seguirei com GET.", response.status_code, url)
                response.close()
                return None
            length = response.headers.get("Content-Length")
            probe = RemoteProbe(
                http_status=response.status_code,
                content_length=int(length) if length and length.isdigit() else None,
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
            )
            response.close()
            return probe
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
    content_type: str | None = None


def _follow_redirects(
    fetch,
    url: str,
    *,
    headers: dict | None = None,
    timeout=DEFAULT_TIMEOUT,
    stream: bool = False,
):
    """Requisição com ``allow_redirects=False`` e allowlist validada a cada salto.

    ``fetch`` é ``session.head``/``session.get``. Redirecionar para domínio fora
    da lista oficial levanta ``ValueError`` antes de qualquer outra requisição.
    """
    current = assert_allowed_url(url)
    for _ in range(MAX_REDIRECTS + 1):
        response = fetch(
            current, headers=headers, timeout=timeout, stream=stream, allow_redirects=False,
        )
        if response.status_code not in _REDIRECT_STATUS:
            return response
        status = response.status_code
        location = response.headers.get("Location")
        response.close()
        if not location:
            raise DownloadError(f"Redirect {status} sem Location em {current}")
        current = assert_allowed_url(urljoin(current, location))
    raise DownloadError(f"Excesso de redirects (>{MAX_REDIRECTS}) a partir de {url}")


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
    expected_total: int | None = None,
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
    - **Sem validador forte** (``ETag``/``Last-Modified``) não há retomada: o
      ``.part`` é descartado e a tentativa recomeça do byte 0, para não colar
      pedaços de entidades diferentes.
    - ``expected_total`` (``Content-Length`` do HEAD) serve de total esperado
      quando a resposta do GET não anuncia ``Content-Length``.
    - Violação de integridade (total != esperado) falha de imediato.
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
        if have > 0 and not (prior_etag or prior_lm):
            # Retomada sem validador forte pode colar bytes de outra entidade.
            logger.warning(
                "Sem ETag/Last-Modified para validar retomada; reiniciando do zero."
            )
            part_path.unlink(missing_ok=True)
            have = 0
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
            response = _follow_redirects(
                session.get, url, headers=headers, timeout=timeout, stream=True,
            )
            if response.status_code in _RETRYABLE_STATUS:
                last_error = DownloadError(f"HTTP {response.status_code}")
                response.close()
                _retry_sleep(attempt, backoff_base, sleep)
                continue
            content_type = response.headers.get("Content-Type")
            if response.status_code == 304:
                etag = response.headers.get("ETag")
                last_modified = response.headers.get("Last-Modified")
                response.close()
                return FetchOutcome(
                    kind="not_modified",
                    http_status=304,
                    etag=etag,
                    last_modified=last_modified,
                    content_type=content_type,
                )
            response.raise_for_status()
            prior_etag = response.headers.get("ETag") or prior_etag
            prior_lm = response.headers.get("Last-Modified") or prior_lm

            remote_length = response.headers.get("Content-Length")
            remote_length = int(remote_length) if remote_length and remote_length.isdigit() else None
            resuming = response.status_code == 206 and have > 0
            base = have if resuming else 0
            if not resuming:
                have = 0
            if remote_length is not None:
                expected_final = base + remote_length
            else:
                expected_final = expected_total
            if expected_final is not None and expected_final > max_size_bytes:
                raise FileTooLargeError(
                    f"Tamanho total esperado ({expected_final}) excede o limite {max_size_bytes}"
                )

            part_path.parent.mkdir(parents=True, exist_ok=True)
            digest = _seeded_sha256(part_path) if resuming else hashlib.sha256()
            written = base
            with part_path.open("ab" if resuming else "wb") as fh:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if stats is not None:
                        stats["bytes_received"] = stats.get("bytes_received", 0) + len(chunk)
                    if written > max_size_bytes:
                        raise FileTooLargeError(
                            f"Download excedeu o limite {max_size_bytes} durante o stream"
                        )
                    fh.write(chunk)
                    digest.update(chunk)
            if expected_final is not None and written != expected_final:
                raise DownloadError(
                    f"Tamanho recebido ({written}) != Content-Length esperado ({expected_final})"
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
                content_type=content_type,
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


def _cleanup_parts(part_path: Path) -> None:
    """Remove ``.part`` e faixas órfãs (``.part.N``) de execuções anteriores."""
    part_path.unlink(missing_ok=True)
    for leftover in part_path.parent.glob(part_path.name + ".*"):
        leftover.unlink(missing_ok=True)


def _count_csv_fields(path: Path) -> int | None:
    """Número de campos da primeira linha (delimitador ``;``), ou ``None``."""
    try:
        with path.open("rb") as fh:
            head = fh.read(_HEADER_SNIFF_BYTES)
    except OSError:
        return None
    line = head.split(b"\n", 1)[0].strip()
    if not line:
        return None
    return line.count(b";") + 1


def _validate_payload(
    path: Path, *, content_type: str | None, expected_fields: int | None
) -> None:
    """Recusa corpo que claramente não é CSV, antes de substituir o arquivo bom.

    Camadas: ``Content-Type`` (HTML/XML), sniff dos primeiros bytes (``<``/NUL)
    e, quando já existe arquivo local, o mesmo número de campos da primeira
    linha. Qualquer recusa levanta ``DownloadError`` e o arquivo anterior
    permanece intacto (nada é versionado nem movido).
    """
    size = path.stat().st_size if path.exists() else 0
    if size == 0:
        raise DownloadError("Corpo vazio: resposta não contém CSV")
    if content_type:
        lowered = content_type.lower()
        if "html" in lowered or "xml" in lowered:
            raise DownloadError(f"Content-Type inesperado para CSV: {content_type!r}")
    with path.open("rb") as fh:
        head = fh.read(_HEADER_SNIFF_BYTES)
    if b"\x00" in head:
        raise DownloadError("Conteúdo binário (byte NUL) não parece CSV")
    first_line = head.split(b"\n", 1)[0]
    sniff = first_line.strip().lstrip(b"\xef\xbb\xbf")
    if sniff.startswith(b"<") or b"<html" in head[:1024].lower():
        raise DownloadError("Conteúdo parece HTML/XML, não CSV")
    if expected_fields is not None:
        fields = first_line.strip().count(b";") + 1
        if fields != expected_fields:
            raise DownloadError(
                f"Cabeçalho com {fields} campos; esperado {expected_fields} "
                "(diferente do arquivo anterior)"
            )


def _range_plan(content_length: int, concurrency: int) -> list[tuple[int, int]]:
    """Divide ``[0, content_length)`` em faixas contíguas e balanceadas.

    O número efetivo de faixas é limitado por ``concurrency``, por
    ``MAX_CONCURRENCY`` e por ``MIN_RANGE_BYTES`` (arquivo pequeno não é
    dividido sem ganho).
    """
    if content_length <= 0:
        return []
    workers = max(1, min(int(concurrency), MAX_CONCURRENCY))
    workers = min(workers, max(1, content_length // MIN_RANGE_BYTES))
    base = content_length // workers
    plan: list[tuple[int, int]] = []
    start = 0
    for index in range(workers):
        end = content_length - 1 if index == workers - 1 else start + base - 1
        plan.append((start, end))
        start = end + 1
    return plan


@dataclass
class _RangePart:
    """Estado de uma faixa durante o download concorrente."""

    index: int
    start: int
    end: int
    path: Path
    attempts: int = 0
    etags: set[str] = field(default_factory=set)
    last_modifieds: set[str] = field(default_factory=set)
    content_type: str | None = None

    @property
    def expected_bytes(self) -> int:
        return self.end - self.start + 1


@dataclass
class RangeOutcome:
    """Resultado da montagem de um arquivo baixado em faixas."""

    total_bytes: int
    sha256: str
    etag: str | None = None
    last_modified: str | None = None
    content_type: str | None = None
    http_status: int = 206
    ranges: int = 0
    attempts: int = 0


class _RangeIntegrityError(DownloadError):
    """Violação de integridade dentro de uma faixa (não recuperável por retry)."""


class _RangeAborted(DownloadError):
    """Outra faixa falhou de forma definitiva; esta foi interrompida."""


def _fetch_range(
    session,
    url: str,
    part: _RangePart,
    *,
    if_range: str | None,
    expected_total: int,
    abort: threading.Event,
    timeout,
    attempts: int,
    backoff_base: float,
    sleep,
) -> None:
    """Baixa ``part`` (uma faixa) com retomada própria, gravando em ``part.path``.

    Só retorna quando a faixa está completa; caso contrário levanta
    :class:`DownloadError` (ou :class:`RangeNotSupported`, que pede fallback).
    """
    expected = part.expected_bytes
    have = part.path.stat().st_size if part.path.exists() else 0
    if have > expected:  # resíduo inconsistente de execução anterior
        part.path.unlink(missing_ok=True)
        have = 0
    digest = _seeded_sha256(part.path) if have else hashlib.sha256()
    last_error: Exception | None = None

    while have < expected:
        if abort.is_set():
            raise _RangeAborted("download em faixas abortado por falha em outra faixa")
        if part.attempts >= attempts:
            break
        part.attempts += 1
        headers = {"Range": f"bytes={part.start + have}-{part.end}"}
        if if_range:
            headers["If-Range"] = if_range
        response = None
        try:
            response = _follow_redirects(
                session.get, url, headers=headers, timeout=timeout, stream=True,
            )
            if response.status_code == 200:
                # Servidor ignorou o Range: não dá para usar este corpo como faixa.
                response.close()
                raise RangeNotSupported(
                    "servidor respondeu 200 a uma requisição Range (ignorou o cabeçalho)"
                )
            if response.status_code in _RETRYABLE_STATUS:
                last_error = DownloadError(f"HTTP {response.status_code}")
                response.close()
                response = None
                _retry_sleep(part.attempts - 1, backoff_base, sleep)
                continue
            if response.status_code != 206:
                response.raise_for_status()
                last_error = DownloadError(f"HTTP {response.status_code} inesperado para Range")
                _retry_sleep(part.attempts - 1, backoff_base, sleep)
                continue

            content_range = response.headers.get("Content-Range")
            if content_range:
                match = _CONTENT_RANGE_RE.fullmatch(content_range.strip())
                if match is None:
                    response.close()
                    raise _RangeIntegrityError(f"Content-Range ilegível: {content_range!r}")
                range_start = int(match.group(1))
                range_end = int(match.group(2))
                range_total = match.group(3)
                if range_start != part.start + have or range_end != part.end:
                    response.close()
                    raise _RangeIntegrityError(
                        f"Content-Range {range_start}-{range_end} não corresponde ao "
                        f"pedido {part.start + have}-{part.end}"
                    )
                if range_total != "*" and int(range_total) != expected_total:
                    response.close()
                    raise _RangeIntegrityError(
                        f"Content-Range total {range_total} != Content-Length do HEAD "
                        f"{expected_total}"
                    )
            etag = response.headers.get("ETag")
            if etag:
                part.etags.add(etag)
            last_modified = response.headers.get("Last-Modified")
            if last_modified:
                part.last_modifieds.add(last_modified)
            content_type = response.headers.get("Content-Type")
            if content_type and not part.content_type:
                part.content_type = content_type

            with part.path.open("ab" if have else "wb") as fh:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if not chunk:
                        continue
                    if abort.is_set():
                        raise _RangeAborted("download em faixas abortado por falha em outra faixa")
                    remaining = expected - have
                    if len(chunk) > remaining:
                        raise _RangeIntegrityError(
                            f"faixa {part.start}-{part.end} recebeu bytes além do esperado "
                            f"({len(chunk)} > {remaining})"
                        )
                    fh.write(chunk)
                    digest.update(chunk)
                    have += len(chunk)
                    if have == expected:
                        break
            if have < expected:
                last_error = DownloadError(f"faixa incompleta ({have}/{expected} bytes)")
                logger.warning(
                    "Faixa %d (%d-%d) incompleta na tentativa %d/%d; retomando.",
                    part.index, part.start, part.end, part.attempts, attempts,
                )
                _retry_sleep(part.attempts - 1, backoff_base, sleep)
        except (RangeNotSupported, _RangeIntegrityError, _RangeAborted):
            if response is not None:
                response.close()
            raise
        except requests.HTTPError as exc:
            last_error = exc
            if response is not None:
                response.close()
            status = exc.response.status_code if exc.response is not None else None
            raise DownloadError(f"HTTP error em {url} (faixa {part.start}-{part.end}): {status}") from exc
        except requests.RequestException as exc:
            last_error = exc
            if response is not None:
                response.close()
            logger.warning(
                "Faixa %d (%d-%d) interrompida na tentativa %d/%d (%s); retomando.",
                part.index, part.start, part.end, part.attempts, attempts, type(exc).__name__,
            )
            _retry_sleep(part.attempts - 1, backoff_base, sleep)
        finally:
            if response is not None:
                response.close()

    if have != expected:
        part.path.unlink(missing_ok=True)
        raise DownloadError(
            f"Faixa {part.start}-{part.end} incompleta após {attempts} tentativas "
            f"({have}/{expected} bytes): {type(last_error).__name__ if last_error else 'sem detalhe'}"
        )


def download_ranges(
    url: str,
    part_path: Path,
    *,
    content_length: int,
    concurrency: int,
    etag: str | None,
    last_modified: str | None,
    session_factory,
    timeout=DEFAULT_TIMEOUT,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    sleep=time.sleep,
    stats: dict | None = None,
) -> RangeOutcome | None:
    """Baixa o arquivo em faixas ``Range`` paralelas e monta na ordem correta.

    - Cada faixa grava em ``<part_path>.<i>`` e retoma do próprio offset em caso
      de reset/timeout (``Range`` + ``If-Range``).
    - Falha de uma faixa é repetida apenas nessa faixa; esgotadas as tentativas,
      o arquivo inteiro falha e os temporários são removidos.
    - O total do ``Content-Range`` de cada faixa precisa bater com
      ``content_length`` (do HEAD): HEAD desatualizado não pode truncar o arquivo.
    - Arquivo final é montado em ``part_path`` com SHA-256 calculado durante a
      cópia; total de bytes é conferido contra ``content_length``.
    - Retorna ``None`` quando o plano tem menos de 2 faixas (arquivo pequeno):
      o chamador deve usar o caminho sequencial.
    - Levanta :class:`RangeNotSupported` se alguma faixa receber ``200``.

    ``session_factory`` é chamada uma vez por thread: ``requests.Session`` não é
    compartilhada entre threads, e o SQLite continua sendo escrito só na thread
    principal (esta função não toca no banco). ``stats`` (opcional) recebe
    ``attempts`` e ``bytes_received`` mesmo quando o download falha.
    """
    if content_length <= 0:
        raise DownloadError(f"Content-Length inválido para download em faixas: {content_length}")
    plan = _range_plan(content_length, concurrency)
    if len(plan) < 2:
        return None

    parts = [
        _RangePart(index=i, start=start, end=end, path=part_path.with_name(f"{part_path.name}.{i}"))
        for i, (start, end) in enumerate(plan)
    ]
    for part in parts:
        part.path.unlink(missing_ok=True)
        part.path.parent.mkdir(parents=True, exist_ok=True)

    if_range = etag or last_modified
    abort = threading.Event()
    errors: list[BaseException] = []

    def _register_stats() -> None:
        if stats is None:
            return
        stats["attempts"] = sum(part.attempts for part in parts)
        stats["bytes_received"] = sum(
            part.path.stat().st_size for part in parts if part.path.exists()
        )

    try:
        with ThreadPoolExecutor(max_workers=len(parts), thread_name_prefix="range") as pool:
            futures = {
                pool.submit(
                    _fetch_range,
                    session_factory(),
                    url,
                    part,
                    if_range=if_range,
                    expected_total=content_length,
                    abort=abort,
                    timeout=timeout,
                    attempts=attempts,
                    backoff_base=backoff_base,
                    sleep=sleep,
                ): part
                for part in parts
            }
            for future in as_completed(futures):
                try:
                    future.result()
                except Exception as exc:  # noqa: BLE001 - agregado e repassado abaixo
                    errors.append(exc)
                    abort.set()  # interrompe as demais faixas o quanto antes
        if errors:
            # Prioriza a causa raiz: falhas em cascata por aborto não a escondem.
            fatal = next(
                (exc for exc in errors if not isinstance(exc, _RangeAborted)),
                errors[0],
            )
            raise fatal

        etags = set().union(*(part.etags for part in parts))
        last_modifieds = set().union(*(part.last_modifieds for part in parts))
        if len(etags) > 1:
            raise DownloadError(f"ETag divergente entre faixas ({sorted(etags)}); arquivo pode ter mudado")
        if len(last_modifieds) > 1:
            raise DownloadError(
                f"Last-Modified divergente entre faixas ({sorted(last_modifieds)}); "
                "arquivo pode ter mudado"
            )
        # Só se compara com o validador que foi de fato enviado em If-Range.
        if etag:
            if etags and etag not in etags:
                raise DownloadError(
                    f"ETag mudou durante o download em faixas ({etag!r} -> {sorted(etags)})"
                )
        elif last_modified and last_modifieds and last_modified not in last_modifieds:
            raise DownloadError(
                "Last-Modified mudou durante o download em faixas "
                f"({last_modified!r} -> {sorted(last_modifieds)})"
            )

        digest = hashlib.sha256()
        total = 0
        with part_path.open("wb") as out:
            for part in parts:
                size = part.path.stat().st_size if part.path.exists() else 0
                if size != part.expected_bytes:
                    raise DownloadError(
                        f"faixa {part.index} tem {size} bytes; esperado {part.expected_bytes}"
                    )
                with part.path.open("rb") as fh:
                    while chunk := fh.read(CHUNK_SIZE):
                        out.write(chunk)
                        digest.update(chunk)
                        total += len(chunk)
        if total != content_length:
            raise DownloadError(
                f"arquivo montado tem {total} bytes; esperado {content_length}"
            )
    except BaseException:
        _register_stats()
        for part in parts:
            part.path.unlink(missing_ok=True)
        part_path.unlink(missing_ok=True)
        raise
    else:
        _register_stats()
        for part in parts:
            part.path.unlink(missing_ok=True)

    logger.info(
        "Download em %d faixas concluído: %d bytes, sha256 %s..",
        len(parts), total, digest.hexdigest()[:8],
    )
    return RangeOutcome(
        total_bytes=total,
        sha256=digest.hexdigest(),
        etag=next(iter(etags)) if etags else etag,
        last_modified=next(iter(last_modifieds)) if last_modifieds else last_modified,
        content_type=next((part.content_type for part in parts if part.content_type), None),
        ranges=len(parts),
        attempts=sum(part.attempts for part in parts),
    )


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
    concurrency: int = 1,
    timeout=DEFAULT_TIMEOUT,
    attempts: int = DEFAULT_ATTEMPTS,
    backoff_base: float = DEFAULT_BACKOFF_BASE,
    sleep=time.sleep,
    session_factory=None,
) -> DownloadResult:
    """Baixa (ou verifica) um único arquivo do catálogo.

    Erros de rede/conteúdo viram ``DownloadResult.status='failed'`` + linha em
    ``download_history`` (nunca lança). Violações de guarda (domínio fora da
    lista oficial, competência inválida) lançam ``ValueError`` — são erros de
    programação/dados que devem interromper a execução.

    ``concurrency > 1`` baixa o corpo em faixas ``Range`` paralelas montadas na
    ordem correta. Se o servidor ignorar ``Range`` ou não anunciar
    ``Content-Length``, recai automaticamente para o download sequencial
    (registrado em ``transfer_mode``/``note``). O SQLite é escrito apenas aqui,
    na thread chamadora.
    """
    if concurrency < 1:
        raise ValueError(f"concurrency deve ser >= 1 (recebido {concurrency!r})")
    url = assert_allowed_url(entry.url)
    if not validate_competencia(entry.competencia):
        raise ValueError(f"Competência inválida: {entry.competencia!r}")
    target = raw_path_for(settings, entry.competencia)
    result = DownloadResult(competencia=entry.competencia, url=url)

    file_id = registry.upsert_file(conn, url=url, competencia=entry.competencia)
    existing = registry.get_file_by_id(conn, file_id)
    history_id = registry.start_history(conn, file_id)

    stored_etag = existing["etag"] if existing else None
    stored_lm = existing["last_modified"] if existing else None
    # O arquivo em disco é a verdade local, mesmo que a linha do banco se perca.
    # Sem isso, um ``raw/`` órfão seria sobrescrito sem passar por ``versions/``.
    local_sha = sha256_file(target) if target.exists() else None
    have_local = local_sha is not None
    local_size = target.stat().st_size if have_local else None
    expected_fields = _count_csv_fields(target) if have_local else None

    part_path = target.with_name(target.name + ".part")
    if session_factory is None:
        session_factory = build_session
    get_stats: dict = {}
    _cleanup_parts(part_path)
    try:
        probe_kwargs = {
            "timeout": timeout,
            "attempts": attempts,
            "backoff_base": backoff_base,
            "sleep": sleep,
        }
        # Com concorrência, o HEAD é necessário mesmo em --force para dimensionar as faixas.
        probe = None if force and concurrency <= 1 else probe_remote(session, url, **probe_kwargs)
        if probe is not None:
            result.http_status = probe.http_status
            if probe.content_length is not None and probe.content_length > max_size_bytes:
                raise FileTooLargeError(
                    f"Content-Length {probe.content_length} excede o limite {max_size_bytes}"
                )
            # ``--force`` nunca pode cair no atalho: precisa re-baixar.
            if not force and have_local and probe.etag and stored_etag and probe.etag == stored_etag:
                return _finish_unchanged(
                    conn, settings, result, file_id, history_id, target, local_sha, local_size,
                    etag=probe.etag, last_modified=probe.last_modified,
                )
            if (
                not force
                and have_local
                and probe.last_modified
                and stored_lm
                and probe.last_modified == stored_lm
            ):
                return _finish_unchanged(
                    conn, settings, result, file_id, history_id, target, local_sha, local_size,
                    etag=probe.etag or stored_etag, last_modified=probe.last_modified,
                )

        conditional: dict[str, str] = {}
        if have_local and not force:
            if stored_etag:
                conditional["If-None-Match"] = stored_etag
            if stored_lm:
                conditional["If-Modified-Since"] = stored_lm

        _cleanup_parts(part_path)  # resíduo de execução anterior interrompida
        outcome = None
        if concurrency > 1:
            if probe is None or probe.content_length is None:
                result.transfer_mode = "sequential"
                result.note = "sem Content-Length confiável; download sequencial"
                logger.info(
                    "Competência %s: sem Content-Length para dividir em faixas; "
                    "usando download sequencial.", entry.competencia,
                )
            else:
                try:
                    range_outcome = download_ranges(
                        url, part_path,
                        content_length=probe.content_length,
                        concurrency=concurrency,
                        etag=probe.etag,
                        last_modified=probe.last_modified,
                        session_factory=session_factory,
                        timeout=timeout,
                        attempts=attempts,
                        backoff_base=backoff_base,
                        sleep=sleep,
                        stats=get_stats,
                    )
                except RangeNotSupported as exc:
                    result.transfer_mode = "sequential-fallback"
                    result.note = f"servidor ignorou Range ({exc}); download sequencial"
                    logger.warning(
                        "Competência %s: servidor ignorou Range; recuando para download sequencial.",
                        entry.competencia,
                    )
                else:
                    if range_outcome is None:
                        result.transfer_mode = "sequential"
                        result.note = "arquivo pequeno para dividir em faixas"
                    else:
                        result.transfer_mode = "ranges"
                        result.note = f"{range_outcome.ranges} faixas Range"
                        result.attempts = range_outcome.attempts
                        result.http_status = range_outcome.http_status
                        outcome = FetchOutcome(
                            kind="complete",
                            http_status=range_outcome.http_status,
                            sha256=range_outcome.sha256,
                            total_bytes=range_outcome.total_bytes,
                            etag=range_outcome.etag,
                            last_modified=range_outcome.last_modified or probe.last_modified,
                            content_type=range_outcome.content_type,
                        )

        if outcome is None:
            outcome = download_body(
                session, url, part_path,
                max_size_bytes=max_size_bytes, timeout=timeout, attempts=attempts,
                backoff_base=backoff_base, sleep=sleep,
                conditional_headers=conditional or None,
                expected_total=(
                    probe.content_length if probe is not None and probe.content_length else None
                ),
                stats=get_stats,
            )
            if result.transfer_mode is None:
                result.transfer_mode = "sequential"
            if not result.attempts:
                result.attempts = int(get_stats.get("attempts", 1))
            result.http_status = outcome.http_status
        if outcome.kind == "not_modified":
            return _finish_unchanged(
                conn, settings, result, file_id, history_id, target, local_sha, local_size,
                etag=outcome.etag or stored_etag,
                last_modified=outcome.last_modified or stored_lm,
            )

        # Recusa HTML/binário/cabeçalho incompatível ANTES de tocar no arquivo bom.
        _validate_payload(
            part_path, content_type=outcome.content_type, expected_fields=expected_fields,
        )

        new_sha = outcome.sha256
        downloaded = outcome.total_bytes
        new_etag = outcome.etag
        new_lm = outcome.last_modified
        result.bytes_downloaded = downloaded
        collected_at = registry.utcnow_iso()

        if have_local and local_sha == new_sha:
            os.replace(part_path, target)  # bytes idênticos; substituição inofensiva
            # Re-baixar por --force é uma coleta, não um check de ETag.
            status = "downloaded" if force else "unchanged"
        elif have_local:
            versioned = _archive_version(
                target, local_sha, existing["collected_at"] if existing else None,
            )
            result.versioned_path = store_relative(settings, versioned)
            os.replace(part_path, target)
            status = "updated"
            logger.warning(
                "Arquivo da competência %s MUDOU na fonte: sha %s.. -> %s.. (versão anterior em %s)",
                entry.competencia, (local_sha or "")[:8], new_sha[:8], versioned.name,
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
        _finish_history(
            conn, history_id,
            http_status=result.http_status, bytes_downloaded=downloaded, error=None,
            attempts=result.attempts, partial_bytes=0,
        )
        _cleanup_parts(part_path)
        result.status = status
        result.path = store_relative(settings, target)
        result.sha256 = new_sha
        result.size_bytes = downloaded
        return result

    except FileTooLargeError as exc:
        result.partial_bytes = int(get_stats.get("bytes_received", 0) or 0)
        result.attempts = result.attempts or int(get_stats.get("attempts", 0) or 0)
        return _finish_failure(
            conn, result, file_id, history_id, part_path,
            status="skipped_too_large", error=str(exc),
        )
    except Exception as exc:
        result.partial_bytes = int(get_stats.get("bytes_received", 0) or 0)
        result.attempts = result.attempts or int(get_stats.get("attempts", 0) or 0)
        logger.exception("Falha ao coletar competência %s", entry.competencia)
        return _finish_failure(
            conn, result, file_id, history_id, part_path,
            status="failed", error=f"{type(exc).__name__}: {exc}",
        )


def _finish_unchanged(
    conn, settings, result: DownloadResult, file_id: int, history_id: int,
    target: Path, local_sha: str | None, size_bytes: int | None, *,
    etag: str | None, last_modified: str | None,
) -> DownloadResult:
    if local_sha:
        # Cura o banco quando o registro estava ausente/incompleto.
        registry.mark_file_collected(
            conn, file_id, status="unchanged", sha256=local_sha, size_bytes=size_bytes,
            etag=etag, last_modified=last_modified,
        )
    else:
        registry.mark_file_collected(
            conn, file_id, status="unchanged", etag=etag, last_modified=last_modified,
        )
    _finish_history(
        conn, history_id, http_status=result.http_status, bytes_downloaded=0, error=None,
        attempts=result.attempts or 1, partial_bytes=0,
    )
    _cleanup_parts(target.with_name(target.name + ".part"))
    result.status = "unchanged"
    result.path = store_relative(settings, target) if target.exists() else None
    result.sha256 = local_sha
    result.size_bytes = size_bytes
    result.transfer_mode = result.transfer_mode or "check"
    logger.info("Competência %s inalterada na fonte (check sem download).", result.competencia)
    return result


def _finish_history(
    conn,
    history_id: int,
    *,
    http_status: int | None,
    bytes_downloaded: int,
    error: str | None,
    attempts: int,
    partial_bytes: int,
) -> None:
    """Fecha ``download_history`` incluindo tentativas quando o schema suportar.

    ``registry.py`` não pertence a este escopo: se as colunas ``attempts`` e
    ``bytes_partial`` existirem (ver relatório), são preenchidas; caso contrário
    a chamada mantém a API antiga sem erro.
    """
    extra: dict = {}
    try:
        parameters = signature(registry.finish_history).parameters
    except (TypeError, ValueError):  # pragma: no cover - função exótica
        parameters = {}
    if "attempts" in parameters:
        extra["attempts"] = attempts
    if "bytes_partial" in parameters:
        extra["bytes_partial"] = partial_bytes
    registry.finish_history(
        conn, history_id,
        http_status=http_status, bytes_downloaded=bytes_downloaded, error=error, **extra,
    )


def _finish_failure(
    conn, result: DownloadResult, file_id: int, history_id: int, part_path: Path,
    *, status: str, error: str,
) -> DownloadResult:
    _cleanup_parts(part_path)
    registry.mark_file_collected(conn, file_id, status=status)
    _finish_history(
        conn, history_id, http_status=result.http_status,
        bytes_downloaded=result.bytes_downloaded, error=error,
        attempts=result.attempts, partial_bytes=result.partial_bytes,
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
    concurrency: int = 1,
    sleep=time.sleep,
    session_factory=None,
) -> list[DownloadResult]:
    """Coleta incremental de um subconjunto (ou de todos) os arquivos do catálogo.

    ``concurrency`` é repassado a :func:`download_one` (faixas Range por
    arquivo). Arquivos continuam sendo processados em série, de propósito: o
    SQLite operacional é escrito apenas na thread chamadora e a fonte já
    demonstrou instabilidade sob carga.
    """
    if concurrency < 1:
        raise ValueError(f"concurrency deve ser >= 1 (recebido {concurrency!r})")
    by_competencia = {e.competencia: e for e in entries}
    selected = competencias if competencias else sorted(by_competencia)
    results: list[DownloadResult] = []
    # D010: recuo para 1 conexão se a fonte falhar em série. A degradação vale
    # para o restante da execução; não insistimos em 4 faixas contra um servidor
    # que já mostrou instabilidade.
    effective_concurrency = concurrency
    network_failures = 0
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
        try:
            result = download_one(
                conn, entry, settings, session,
                max_size_bytes=max_size_bytes, attempts=attempts, force=force,
                concurrency=effective_concurrency, sleep=sleep, session_factory=session_factory,
            )
        except ValueError as exc:
            # Entrada inválida (domínio fora da allowlist, competência malformada)
            # não pode derrubar a coleta das demais.
            logger.error(
                "Competência %s ignorada por entrada inválida: %s", competencia, exc,
            )
            results.append(
                DownloadResult(
                    competencia=competencia, url=getattr(entry, "url", ""),
                    status="failed", error=f"entrada inválida: {exc}",
                )
            )
            continue
        results.append(result)
        if result.status == "failed" and (
            result.http_status is None or result.http_status in _RETRYABLE_STATUS
        ):
            network_failures += 1
        elif result.status != "failed":
            network_failures = 0
        if network_failures >= 2 and effective_concurrency > 1:
            logger.warning(
                "Recuo D010: %d falhas de rede consecutivas com %d conexões por arquivo "
                "(última: %s — %s); passando a 1 conexão no restante da execução.",
                network_failures, effective_concurrency, competencia, result.error,
            )
            effective_concurrency = 1
            network_failures = 0
    return results


__all__ = [
    "CHUNK_SIZE",
    "DEFAULT_CONCURRENCY",
    "DEFAULT_MAX_SIZE_BYTES",
    "MAX_CONCURRENCY",
    "MIN_RANGE_BYTES",
    "DownloadError",
    "DownloadResult",
    "FetchOutcome",
    "FileTooLargeError",
    "RangeNotSupported",
    "RangeOutcome",
    "build_session",
    "download_body",
    "download_one",
    "download_ranges",
    "probe_remote",
    "raw_path_for",
    "resolve_stored",
    "sha256_file",
    "store_relative",
    "update_competencias",
]
