"""Descoberta do catálogo de CSVs oficiais publicados pelo portal da transparência.

A página ``https://jeap.rio.rj.gov.br/contrachequeapi/transparencia`` lista os
arquivos mensais consolidados através de âncoras ``<a>`` cujo ``href`` aponta
para ``https://contrachequedoc.rio.gov.br/repositorio/ArquivoTCYYYYMM.csv``.

Este módulo faz o parse tolerante desse HTML (sem hardcodar competências),
valida as competências encontradas e persiste o catálogo em ``data/metadata/``
(arquivo datado + ``catalog_latest.json``).

Observações da fonte (verificadas em 2026-11):
- A página informa que os arquivos ficam disponíveis a partir do dia 7 de cada
  mês, com atualizações nos dias 12 e 20 — ou seja, arquivos de competências
  passadas PODEM ser substituídos (o downloader trata isso com versionamento).
- A base é "consolidada dos últimos 60 meses": a janela desliza e competências
  antigas podem desaparecer do catálogo com o tempo.
"""

from __future__ import annotations

import html as html_lib
import json
import logging
import re
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urljoin, urlsplit

logger = logging.getLogger(__name__)

CATALOG_URL = "https://jeap.rio.rj.gov.br/contrachequeapi/transparencia"

#: Repositório direto dos CSVs (mesmo host oficial da allowlist).
DIRECT_URL_TEMPLATE = "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC{competencia}.csv"

#: Entradas obtidas por sondagem direta, fora da janela publicada no catálogo.
#: Vive em arquivo separado para não poluir o snapshot oficial.
CATALOG_EXTRA_FILENAME = "catalog_extra.json"
EXTRA_ORIGIN = "direct-probe"

#: Redirecionamentos: cada ``Location`` é validado contra a allowlist antes de
#: qualquer nova requisição (nunca seguir às cegas).
_REDIRECT_STATUS = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 5

#: Domínios oficiais que o código desta camada pode acessar.
ALLOWED_HOSTS = frozenset({"jeap.rio.rj.gov.br", "contrachequedoc.rio.gov.br"})

_ANCHOR_RE = re.compile(r"<a\b(?P<attrs>[^>]*)>(?P<inner>.*?)</a\s*>", re.IGNORECASE | re.DOTALL)
_HREF_RE = re.compile(r"""href\s*=\s*(?P<q>["'])(?P<href>.*?)(?P=q)""", re.IGNORECASE | re.DOTALL)
_ATTR_RE_TMPL = r"""{name}\s*=\s*(?P<q>["'])(?P<val>.*?)(?P=q)"""
_TAG_RE = re.compile(r"<[^>]*>")
_CSV_HREF_RE = re.compile(r"\.csv(?:[?#]|$)", re.IGNORECASE)
_COMPETENCIA_RE = re.compile(r"(\d{6})\.csv(?:[?#]|$)", re.IGNORECASE)
_COMPETENCIA_FALLBACK_RE = re.compile(r"(\d{6})")


class CatalogParseError(RuntimeError):
    """HTML da fonte não contém nenhum link de CSV reconhecível."""


@dataclass(frozen=True)
class CatalogEntry:
    """Um arquivo CSV oficial listado no portal."""

    url: str
    competencia: str  # YYYYMM
    display_name: str

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def year(self) -> str:
        return self.competencia[:4]

    @property
    def month(self) -> str:
        return self.competencia[4:]


def validate_competencia(value: str) -> bool:
    """True se ``value`` é YYYYMM com mês 01..12 e ano plausível (1990..2100)."""
    if not re.fullmatch(r"\d{6}", value or ""):
        return False
    year, month = int(value[:4]), int(value[4:])
    return 1990 <= year <= 2100 and 1 <= month <= 12


def assert_allowed_url(url: str) -> str:
    """Garante que só acessamos os domínios oficiais. Retorna a URL validada."""
    host = (urlsplit(url).hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError(f"Domínio não permitido para acesso: {host!r}")
    return url


def _follow_redirects(
    fetch,
    url: str,
    *,
    headers: dict | None = None,
    timeout: tuple[int, int] = (20, 30),
    stream: bool = False,
):
    """Requisição com ``allow_redirects=False`` e allowlist validada por salto.

    ``fetch`` é ``session.head``/``session.get``. Qualquer ``Location`` fora
    dos domínios oficiais levanta ``ValueError`` antes de nova conexão.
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
            raise ValueError(f"Redirect {status} sem Location em {current}")
        current = assert_allowed_url(urljoin(current, location))
    raise ValueError(f"Excesso de redirects (>{MAX_REDIRECTS}) a partir de {url}")


def _extract_attr(attrs: str, name: str) -> str | None:
    match = re.search(_ATTR_RE_TMPL.format(name=name), attrs, re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return html_lib.unescape(match.group("val")).strip()


def _extract_competencia(href: str) -> str | None:
    """Extrai YYYYMM de um href de CSV; tolera mudanças no nome do arquivo."""
    match = _COMPETENCIA_RE.search(href)
    candidates: Iterable[str] = (match.group(1),) if match else _COMPETENCIA_FALLBACK_RE.findall(href)
    for candidate in candidates:
        if validate_competencia(candidate):
            return candidate
    return None


def _display_name(attrs: str, inner: str, url: str) -> str:
    text = html_lib.unescape(_TAG_RE.sub("", inner)).strip()
    for candidate in (text, _extract_attr(attrs, "download"), _extract_attr(attrs, "title")):
        if candidate:
            return candidate
    return url.rsplit("/", 1)[-1].split("?")[0]


def parse_catalog_html(html_text: str, base_url: str = CATALOG_URL) -> list[CatalogEntry]:
    """Extrai as entradas do catálogo a partir do HTML da página.

    Tolerante a: URLs relativas, atributos em qualquer ordem/aspas, texto do
    link com marcação interna, nomes de exibição vindos de ``download``/``title``,
    links duplicados (deduplica por competência) e ruído no HTML.
    """
    entries: dict[str, CatalogEntry] = {}
    for anchor in _ANCHOR_RE.finditer(html_text):
        attrs, inner = anchor.group("attrs"), anchor.group("inner")
        href_match = _HREF_RE.search(attrs)
        if not href_match:
            continue
        href = html_lib.unescape(href_match.group("href")).strip()
        if not href or not _CSV_HREF_RE.search(href):
            continue
        url = assert_allowed_url(urljoin(base_url, href))
        competencia = _extract_competencia(url)
        if competencia is None:
            logger.debug("Link CSV sem competência reconhecível ignorado: %s", url)
            continue
        if competencia in entries:
            logger.debug("Competência %s duplicada no HTML; mantendo a primeira.", competencia)
            continue
        entries[competencia] = CatalogEntry(
            url=url,
            competencia=competencia,
            display_name=_display_name(attrs, inner, url),
        )
    if not entries:
        raise CatalogParseError(
            "Nenhum link de CSV (ArquivoTC*.csv) encontrado na página — o layout da "
            "fonte pode ter mudado; parse do catálogo precisa ser revisado."
        )
    return sorted(entries.values(), key=lambda e: e.competencia)


def fetch_catalog_html(
    session,
    url: str = CATALOG_URL,
    timeout: tuple[int, int] = (30, 60),
    attempts: int = 4,
    backoff_base: float = 2.0,
    sleep=time.sleep,
) -> str:
    """Baixa o HTML da página do catálogo (somente domínios oficiais).

    O servidor da fonte é reconhecidamente instável (timeouts ocasionais),
    portanto há retry com backoff exponencial para erros de rede e 5xx/429.
    """
    import requests  # import local para manter o módulo leve em testes

    assert_allowed_url(url)
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            response = _follow_redirects(session.get, url, timeout=timeout)
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = RuntimeError(f"HTTP {response.status_code}")
                response.close()
            else:
                response.raise_for_status()
                encoding = response.encoding or "utf-8"
                return response.content.decode(encoding, errors="replace")
        except requests.RequestException as exc:
            last_error = exc
            if isinstance(exc, requests.HTTPError):
                raise  # 4xx (exceto 429) não é recuperável
        if attempt < attempts - 1:
            sleep(backoff_base * (2 ** attempt))
    raise CatalogParseError(f"Falha ao obter a página do catálogo após {attempts} tentativas: {last_error}")


def build_catalog_payload(entries: list[CatalogEntry], source_url: str = CATALOG_URL) -> dict:
    """Payload JSON do catálogo (metadados agregados; nenhum dado pessoal)."""
    competencias = [e.competencia for e in entries]
    return {
        "source_url": source_url,
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "entry_count": len(entries),
        "competencia_min": min(competencias) if competencias else None,
        "competencia_max": max(competencias) if competencias else None,
        "entries": [e.to_dict() for e in entries],
    }


def refresh_catalog(
    session,
    metadata_dir: Path,
    source_url: str = CATALOG_URL,
    timeout: tuple[int, int] = (30, 60),
) -> tuple[dict, Path, Path]:
    """Busca, parseia e salva o catálogo. Retorna (payload, arquivo datado, latest)."""
    html_text = fetch_catalog_html(session, source_url, timeout=timeout)
    entries = parse_catalog_html(html_text, base_url=source_url)
    payload = build_catalog_payload(entries, source_url=source_url)
    dated_path, latest_path = save_catalog(payload, metadata_dir)
    logger.info(
        "Catálogo atualizado: %d arquivos, competências %s..%s",
        payload["entry_count"],
        payload["competencia_min"],
        payload["competencia_max"],
    )
    return payload, dated_path, latest_path


def save_catalog(payload: dict, metadata_dir: Path) -> tuple[Path, Path]:
    """Salva catálogo datado (imutável) + ``catalog_latest.json`` (pontual)."""
    metadata_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
    dated_path = metadata_dir / f"catalog_{stamp}.json"
    latest_path = metadata_dir / "catalog_latest.json"
    _write_json(payload, dated_path)
    _write_json(payload, latest_path)
    return dated_path, latest_path


def load_latest_catalog(metadata_dir: Path) -> dict | None:
    """Carrega ``catalog_latest.json`` se existir."""
    latest_path = metadata_dir / "catalog_latest.json"
    if not latest_path.exists():
        return None
    with latest_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def direct_url_for(competencia: str) -> str:
    """URL direta do CSV para uma competência (valida domínio e competência)."""
    if not validate_competencia(competencia):
        raise ValueError(f"Competência inválida: {competencia!r}")
    return assert_allowed_url(DIRECT_URL_TEMPLATE.format(competencia=competencia))


def iter_competencias(start: str, end: str) -> list[str]:
    """Lista AAAAMM de ``start`` a ``end``, inclusive, em ordem crescente."""
    if not validate_competencia(start) or not validate_competencia(end):
        raise ValueError(f"Intervalo inválido: {start!r}..{end!r}")
    if start > end:
        raise ValueError(f"Intervalo invertido: {start} > {end}")
    year, month = int(start[:4]), int(start[4:])
    out: list[str] = []
    while f"{year:04d}{month:02d}" <= end:
        out.append(f"{year:04d}{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
    return out


def probe_direct(
    session,
    competencia: str,
    *,
    timeout: tuple[int, int] = (20, 30),
    attempts: int = 3,
    backoff_base: float = 2.0,
    sleep=time.sleep,
) -> dict:
    """``HEAD`` na URL direta da competência (nenhum corpo é baixado).

    Classifica em ``present`` (200), ``absent`` (404) ou ``inconclusive``
    (erro de rede/5xx após retries, ou status inesperado). Nunca inventa
    entrada: só ``present`` vira entrada de catálogo.
    """
    import requests  # import local para manter o módulo leve em testes

    url = direct_url_for(competencia)
    verified_at = datetime.now(UTC).isoformat(timespec="seconds")
    outcome: dict = {
        "competencia": competencia,
        "url": url,
        "http_status": None,
        "outcome": "inconclusive",
        "content_length": None,
        "etag": None,
        "last_modified": None,
        "verified_at": verified_at,
        "error": None,
    }
    last_error: str | None = None
    for attempt in range(max(1, attempts)):
        try:
            response = _follow_redirects(session.head, url, timeout=timeout)
            status = response.status_code
            outcome["http_status"] = status
            if status in (403, 405, 501):
                # HEAD não suportado: GET de 1 byte só para saber se existe.
                response = _follow_redirects(
                    session.get, url, headers={"Range": "bytes=0-0"},
                    timeout=timeout, stream=True,
                )
                status = response.status_code
                outcome["http_status"] = status
                response.close()
            if status in (200, 206):
                outcome["outcome"] = "present"
                if status == 206:
                    # GET de 1 byte: o tamanho real está no total do Content-Range.
                    content_range = response.headers.get("Content-Range", "")
                    total = content_range.rsplit("/", 1)[-1].strip()
                    if total.isdigit():
                        outcome["content_length"] = int(total)
                else:
                    length = response.headers.get("Content-Length")
                    if length and length.isdigit():
                        outcome["content_length"] = int(length)
                outcome["etag"] = response.headers.get("ETag")
                outcome["last_modified"] = response.headers.get("Last-Modified")
                response.close()
                return outcome
            response.close()
            if status == 404:
                outcome["outcome"] = "absent"
                return outcome
            if status in (429, 500, 502, 503, 504):
                last_error = f"HTTP {status}"
            else:
                last_error = f"HTTP {status} inesperado"
                break
        except requests.RequestException as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        if attempt < attempts - 1:
            sleep(backoff_base * (2 ** attempt))
    outcome["error"] = last_error
    logger.warning(
        "Sondagem direta inconclusiva para %s: %s", competencia, last_error,
    )
    return outcome


def load_extra_catalog(metadata_dir: Path) -> dict | None:
    """Carrega ``catalog_extra.json`` (entradas de backfill) se existir."""
    path = metadata_dir / CATALOG_EXTRA_FILENAME
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def entries_from_extra_payload(payload: dict) -> list[CatalogEntry]:
    """Reconstrói ``CatalogEntry`` de ``catalog_extra.json``.

    Tolerante a campos extras (``origin``, ``verified_at``, ``http_status``...).
    """
    entries: list[CatalogEntry] = []
    for item in payload.get("entries", []):
        competencia = item.get("competencia", "")
        if not validate_competencia(competencia):
            logger.warning("Entrada de backfill com competência inválida ignorada: %r", competencia)
            continue
        url = item.get("url") or direct_url_for(competencia)
        try:
            url = assert_allowed_url(url)
        except ValueError:
            logger.warning("Entrada de backfill com domínio não permitido ignorada: %s", url)
            continue
        entries.append(
            CatalogEntry(
                url=url,
                competencia=competencia,
                display_name=item.get("display_name") or f"ArquivoTC{competencia}.csv",
            )
        )
    return sorted(entries, key=lambda e: e.competencia)


def merge_entries(
    official: list[CatalogEntry], extra: list[CatalogEntry]
) -> tuple[list[CatalogEntry], list[str]]:
    """Combina catálogo oficial + backfill; o oficial sempre prevalece.

    Retorna ``(entradas_ordenadas, competencias_adicionadas_pelo_backfill)``.
    """
    merged = {entry.competencia: entry for entry in official}
    added: list[str] = []
    for entry in extra:
        if entry.competencia in merged:
            continue
        merged[entry.competencia] = entry
        added.append(entry.competencia)
    return sorted(merged.values(), key=lambda e: e.competencia), sorted(added)


def run_backfill(
    session,
    metadata_dir: Path,
    start: str,
    end: str,
    *,
    timeout: tuple[int, int] = (20, 30),
    attempts: int = 3,
    backoff_base: float = 2.0,
    sleep=time.sleep,
) -> tuple[dict, Path]:
    """Sonda ``start..end`` por URL direta e atualiza ``catalog_extra.json``.

    - Presentes (200) entram em ``entries`` com ``origin="direct-probe"``.
    - 404 vão para ``absent`` (sem inventar entrada).
    - Inconclusivos vão para ``inconclusive``; se a competência já estava
      confirmada em execução anterior, a entrada é **mantida** (com
      ``inconclusive=True`` e verificação atualizada) — uma falha de rede não
      apaga um fato já verificado.
    - Entradas de outras competências já gravadas no arquivo são preservadas.
    - O snapshot oficial (``catalog_*.json``/``catalog_latest.json``) não é tocado.
    """
    competencias = iter_competencias(start, end)
    previous = load_extra_catalog(metadata_dir) or {}
    previous_entries = {
        item["competencia"]: item
        for item in previous.get("entries", [])
        if item.get("competencia")
    }
    previous_absent = {
        item["competencia"]: item
        for item in previous.get("absent", [])
        if item.get("competencia")
    }
    previous_inconclusive = {
        item["competencia"]: item
        for item in previous.get("inconclusive", [])
        if item.get("competencia")
    }
    in_range = set(competencias)
    entries = {k: v for k, v in previous_entries.items() if k not in in_range}
    absent = {k: v for k, v in previous_absent.items() if k not in in_range}
    inconclusive = {k: v for k, v in previous_inconclusive.items() if k not in in_range}
    confirmed = 0
    preserved = 0

    for competencia in competencias:
        probe = probe_direct(
            session, competencia, timeout=timeout, attempts=attempts,
            backoff_base=backoff_base, sleep=sleep,
        )
        if probe["outcome"] == "present":
            entries[competencia] = {
                "competencia": competencia,
                "url": probe["url"],
                "display_name": f"ArquivoTC{competencia}.csv",
                "origin": EXTRA_ORIGIN,
                "verified_at": probe["verified_at"],
                "http_status": probe["http_status"],
                "content_length": probe["content_length"],
                "etag": probe["etag"],
                "last_modified": probe["last_modified"],
            }
            confirmed += 1
        elif probe["outcome"] == "absent":
            absent[competencia] = {
                "competencia": competencia,
                "url": probe["url"],
                "http_status": probe["http_status"],
                "verified_at": probe["verified_at"],
            }
        else:
            previous_entry = previous_entries.get(competencia)
            if previous_entry:
                kept = dict(previous_entry)
                kept.update(
                    verified_at=probe["verified_at"],
                    http_status=probe["http_status"],
                    inconclusive=True,
                    last_probe_error=probe["error"],
                )
                kept.setdefault("origin", EXTRA_ORIGIN)
                entries[competencia] = kept
                preserved += 1
                logger.warning(
                    "Backfill %s: sondagem inconclusiva (%s); entrada anterior preservada.",
                    competencia, probe["error"],
                )
            inconclusive[competencia] = {
                "competencia": competencia,
                "url": probe["url"],
                "http_status": probe["http_status"],
                "verified_at": probe["verified_at"],
                "error": probe["error"],
                "entry_preserved": bool(previous_entry),
            }

    payload = {
        "origin": EXTRA_ORIGIN,
        "source_url_template": DIRECT_URL_TEMPLATE,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "probe_from": start,
        "probe_to": end,
        "probed_count": len(competencias),
        "entry_count": len(entries),
        "present_count": confirmed,
        "preserved_count": preserved,
        "absent_count": sum(1 for c in competencias if c in absent),
        "inconclusive_count": sum(1 for c in competencias if c in inconclusive),
        "entries": [entries[k] for k in sorted(entries)],
        "absent": [absent[k] for k in sorted(absent)],
        "inconclusive": [inconclusive[k] for k in sorted(inconclusive)],
    }
    metadata_dir.mkdir(parents=True, exist_ok=True)
    path = metadata_dir / CATALOG_EXTRA_FILENAME
    _write_json(payload, path)
    logger.info(
        "Backfill %s..%s: %d confirmados, %d preservados, %d ausentes (404), "
        "%d inconclusivos; salvo em %s",
        start, end, payload["present_count"], payload["preserved_count"],
        payload["absent_count"], payload["inconclusive_count"], path,
    )
    return payload, path


def entries_from_payload(payload: dict) -> list[CatalogEntry]:
    """Reconstrói ``CatalogEntry`` a partir de um payload de catálogo."""
    return [CatalogEntry(**item) for item in payload.get("entries", [])]


def _write_json(payload: dict, path: Path) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    tmp.replace(path)


def catalog_summary(payload: dict) -> str:
    """Resumo textual agregado (seguro para logs/relatórios)."""
    return (
        f"{payload['entry_count']} arquivos | "
        f"competências {payload['competencia_min']}..{payload['competencia_max']} | "
        f"coletado em {payload['fetched_at']}"
    )


__all__ = [
    "ALLOWED_HOSTS",
    "CATALOG_EXTRA_FILENAME",
    "CATALOG_URL",
    "DIRECT_URL_TEMPLATE",
    "EXTRA_ORIGIN",
    "CatalogEntry",
    "CatalogParseError",
    "assert_allowed_url",
    "build_catalog_payload",
    "catalog_summary",
    "direct_url_for",
    "entries_from_extra_payload",
    "entries_from_payload",
    "fetch_catalog_html",
    "iter_competencias",
    "load_extra_catalog",
    "load_latest_catalog",
    "merge_entries",
    "parse_catalog_html",
    "probe_direct",
    "refresh_catalog",
    "run_backfill",
    "save_catalog",
    "validate_competencia",
]
