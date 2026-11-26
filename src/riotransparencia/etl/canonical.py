"""Normalização canônica: decoding, parsing monetário estrito, hashing e IO atômico.

Nenhuma função aqui interpreta ou "corrige" dado: apenas decodifica sem perda,
valida formato por regex e calcula identidade (SHA-256). A regra de nunca usar
``errors="replace"`` vem de D045: byte indefinido em cp1252 vira ``latin-1``
(byte→codepoint, sem perda), nunca caractere substituído.

Formatos medidos (DATA_SOURCES §4–6) e aqui exigidos:

- encoding cp1252 estrito (fallback lossless para latin-1);
- delimitador ``;``, terminador CRLF, sem quoting (``quote_char=None``);
- 1 cabeçalho + N linhas de dados; linhas em branco não são registros;
- 6 colunas monetárias em ``^\\d+,\\d{2}$`` (sem milhar); ``REMUNERAÇÃO LÍQUIDA``
  admite sinal negativo (10.349 linhas medidas, só nessa coluna — D048);
- ``MATRICULA`` é texto: zeros à esquerda preservados (D044).
"""

from __future__ import annotations

import codecs
import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from riotransparencia.etl.errors import StagingError
from riotransparencia.etl.versions import CANONICAL_COLUMNS

MONEY_RE = re.compile(r"^\d+,\d{2}$")
SIGNED_MONEY_RE = re.compile(r"^-\d+,\d{2}$")
NEGATIVE_MONEY_RE = SIGNED_MONEY_RE
MATRICULA_RE = re.compile(r"^\d+$")
COMPETENCIA_RE = re.compile(r"^\d{4}(0[1-9]|1[0-2])$")


def money_pattern(column: str, *, allow_negative: bool) -> str:
    """Regex de validação monetária por coluna.

    O padrão documentado é ``^\\d+,\\d{2}$``. Para as colunas em
    ``MONEY_COLUMNS_ALLOW_NEGATIVE`` o sinal negativo medido na fonte é aceito
    explicitamente; não é inferência de formato nem correção de valor.
    """
    if allow_negative:
        return r"^-\d+,\d{2}$|^\d+,\d{2}$"
    return MONEY_RE.pattern

DELIMITER = ";"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_bytes: int = 8 << 20) -> str:
    """SHA-256 em stream (não carrega o arquivo inteiro)."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()


def validate_competencia(competencia: str) -> str:
    """Valida ``YYYYMM`` (mês 01–12) e devolve normalizado como texto."""
    value = str(competencia).strip()
    if not COMPETENCIA_RE.fullmatch(value):
        raise ValueError(f"competência inválida: {value!r} (esperado AAAAMM)")
    return value


def parse_money(text: str, *, allow_negative: bool = False) -> Decimal:
    """Converte ``"1234,56"`` em ``Decimal('1234.56')`` estrito.

    Qualquer formato fora de ``^\\d+,\\d{2}$`` (ou de ``^-?\\d+,\\d{2}$`` quando
    ``allow_negative``) levanta ``ValueError`` — sem ``None``, sem
    arredondamento, sem separador de milhar inferido.
    """
    pattern = r"^-?\d+,\d{2}$" if allow_negative else MONEY_RE.pattern
    if not re.fullmatch(pattern, text):
        raise ValueError("valor monetário fora do padrão esperado")
    return Decimal(text.replace(",", "."))


@dataclass(frozen=True)
class SourceData:
    """Leitura física do CSV bruto, já decodificada e contada.

    Guarda apenas o necessário para o parse: linhas de dados (texto original,
    sem o ``\\r``), o número físico de cada linha de dados (cabeçalho = 1) e as
    contagens da varredura estrutural. Linhas em branco são contadas, não
    viram registro.
    """

    encoding: str
    encoding_method: str
    physical_lines: int
    blank_lines: int
    header: tuple[str, ...]
    data_lines: tuple[str, ...]
    source_lines: tuple[int, ...]
    field_counts: dict[int, int]
    ragged_lines: tuple[int, ...]


def decode_source(raw: bytes) -> tuple[str, str, str]:
    """Decodifica o arquivo inteiro sem perda; devolve ``(texto, encoding, método)``.

    Ordem: BOM UTF-8 → utf-8 estrito → cp1252 estrito → latin-1 (lossless).
    """
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode("utf-8-sig"), "utf-8-sig", "bom"
    for encoding in ("utf-8", "cp1252"):
        try:
            return raw.decode(encoding), encoding, "strict-decode"
        except UnicodeDecodeError:
            continue
    # latin-1 mapeia todo byte em codepoint: nunca falha, nunca substitui.
    return raw.decode("latin-1"), "latin-1", "fallback"


def read_source(path: Path) -> SourceData:
    """Lê o CSV bruto e devolve a varredura estrutural, sem interpretar valores.

    Levanta ``StagingError`` se o cabeçalho não for exatamente o schema canônico
    (10 colunas, mesma ordem) — antes de qualquer leitura tabular.
    """
    raw = Path(path).read_bytes()
    text, encoding, method = decode_source(raw)
    # ``split`` explícito em "\n": preserva a contagem física mesmo com CRLF.
    physical = text.split("\n")
    if physical and physical[-1] == "":
        physical.pop()  # terminador final não é linha

    header: tuple[str, ...] | None = None
    data_lines: list[str] = []
    source_lines: list[int] = []
    field_counts: dict[int, int] = {}
    ragged: list[int] = []
    blank_lines = 0

    for index, raw_line in enumerate(physical, start=1):
        line = raw_line.removesuffix("\r")
        if not line.strip():
            blank_lines += 1
            continue
        fields = line.split(DELIMITER)
        fields_count = len(fields)
        field_counts[fields_count] = field_counts.get(fields_count, 0) + 1
        if header is None:
            header = tuple(fields)
            continue
        if fields_count != len(CANONICAL_COLUMNS):
            if len(ragged) < 20:
                ragged.append(index)
            continue
        data_lines.append(line)
        source_lines.append(index)

    if header is None:
        raise StagingError("arquivo sem cabeçalho legível")
    if header != CANONICAL_COLUMNS:
        raise StagingError(
            "schema divergente do canônico",
            detalhes={
                "colunas_lidas": list(header),
                "colunas_esperadas": list(CANONICAL_COLUMNS),
                "mesma_ordem": header == CANONICAL_COLUMNS,
            },
        )
    if ragged:
        raise StagingError(
            "linha com número de campos diferente de 10",
            detalhes={
                "linhas_afetadas": len(ragged),
                "primeiras_linhas": ragged,
                "distribuicao_campos": {str(k): v for k, v in sorted(field_counts.items())},
            },
        )

    return SourceData(
        encoding=encoding,
        encoding_method=method,
        physical_lines=len(physical),
        blank_lines=blank_lines,
        header=header,
        data_lines=tuple(data_lines),
        source_lines=tuple(source_lines),
        field_counts=field_counts,
        ragged_lines=tuple(ragged),
    )


def build_fingerprint(
    *,
    competencia: str,
    arquivo_sha256: str,
    etl_version: str,
    layout_version: int,
    staging_schema_version: int,
    conjuntos_version: str,
    conjuntos_sha256: str,
) -> str:
    """Fingerprint lógico do build (idempotência sem depender de bytes).

    Muda quando o arquivo de origem muda, quando a regra de negócio muda
    (``ETL_VERSION``), quando o layout muda ou quando um conjunto de folha muda.
    """
    payload = "|".join(
        [
            competencia,
            arquivo_sha256,
            etl_version,
            str(layout_version),
            str(staging_schema_version),
            conjuntos_version,
            conjuntos_sha256,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Grava ``data`` em ``path`` de forma atômica no mesmo diretório.

    Usa arquivo temporário + ``os.replace``. Em Windows, ``os.replace`` falha se
    o destino estiver aberto por outro processo; o chamador decide o retry.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{uuid.uuid4().hex[:8]}")
    try:
        with tmp.open("wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def replace_with_retry(src: Path, dst: Path, *, attempts: int = 4, delay: float = 0.25) -> None:
    """``os.replace`` com retry curto (DuckDB/antivírus podem abrir o destino)."""
    import time

    last: OSError | None = None
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:  # PermissionError no Windows
            last = exc
            if attempt + 1 < attempts:
                time.sleep(delay * (attempt + 1))
    raise last  # type: ignore[misc]


__all__ = [
    "DELIMITER",
    "MATRICULA_RE",
    "MONEY_RE",
    "NEGATIVE_MONEY_RE",
    "SIGNED_MONEY_RE",
    "SourceData",
    "atomic_write_bytes",
    "atomic_write_text",
    "build_fingerprint",
    "decode_source",
    "money_pattern",
    "parse_money",
    "read_source",
    "replace_with_retry",
    "sha256_bytes",
    "sha256_file",
    "validate_competencia",
]
