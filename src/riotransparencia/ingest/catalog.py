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
            response = session.get(url, timeout=timeout)
            if response.status_code in (429, 500, 502, 503, 504):
                last_error = RuntimeError(f"HTTP {response.status_code}")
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
    "CATALOG_URL",
    "CatalogEntry",
    "CatalogParseError",
    "assert_allowed_url",
    "build_catalog_payload",
    "catalog_summary",
    "entries_from_payload",
    "fetch_catalog_html",
    "load_latest_catalog",
    "parse_catalog_html",
    "refresh_catalog",
    "save_catalog",
    "validate_competencia",
]
