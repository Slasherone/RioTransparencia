"""Inspeção estrutural e de qualidade dos CSVs oficiais baixados.

Produz SOMENTE metadados agregados (nomes de colunas, contagens, taxas de
nulos/vazios, padrões de formato, min/max de colunas numéricas). Nenhum valor
de linha individual é gravado nos relatórios — as linhas da folha são dados
pessoais (ver AGENTS.md).

Etapas:
1. Detecção de encoding (BOM → utf-8 estrito → cp1252 → latin-1).
2. Detecção de delimitador e terminador de linha.
3. Varredura estrutural do arquivo bruto (linhas físicas, distribuição de
   campos por linha, aspas duplas) — feita em bytes, independente do Polars,
   para detectar truncamento/linhas malformadas antes de qualquer parse.
4. Transcode temporário para UTF-8 (quando necessário) — o Polars só lê UTF-8.
5. Leitura estrita (inferência de tipos em todo o arquivo) + leitura textual
   (tudo como string, campos vazios preservados como "").
6. Estatísticas por coluna, duplicidades exatas, colunas de competência.
7. Persistência em ``data/metadata/inspection_<YYYYMM>.json`` e comparação
   entre competências.

Quoting: os arquivos da fonte **não usam quoting** e contêm, esporadicamente,
aspas duplas soltas dentro de campos de texto (2 linhas por arquivo em
202111/202610). Com o quoting padrão do Polars, essas aspas abrem uma região
citada que engole dezenas de milhares de linhas. Por isso a leitura é feita
com ``quote_char=None``; o parâmetro existe para permitir leitura padrão em
outros arquivos, e a varredura estrutural registra as aspas encontradas.
"""

from __future__ import annotations

import codecs
import json
import logging
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from riotransparencia.core.config import Settings
from riotransparencia.ingest import registry
from riotransparencia.ingest.downloader import resolve_stored, sha256_file

logger = logging.getLogger(__name__)

INSPECT_VERSION = "1.2.0"

DELIMITER_CANDIDATES = (";", ",", "\t", "|")

#: Padrões de formato avaliados sobre os valores não-vazios (taxas agregadas).
VALUE_PATTERNS: dict[str, str] = {
    "date_br": r"^\d{2}/\d{2}/\d{4}$",
    "date_iso": r"^\d{4}-\d{2}-\d{2}$",
    "competencia_yyyymm": r"^\d{6}$",
    "mes_ano": r"^\d{2}/\d{4}$",
    "integer": r"^-?\d+$",
    # decimal com separador de milhar (1.234,56)
    "decimal_br": r"^-?\d{1,3}(?:\.\d{3})*,\d{1,2}$",
    # decimal sem separador de milhar (1234,56) — formato da fonte oficial
    "decimal_br_plain": r"^-?\d+,\d{1,2}$",
    "decimal_us": r"^-?\d+\.\d+$",
    # inteiro com zero à esquerda: identificador que NÃO pode virar número
    "leading_zero_int": r"^0\d+$",
}

#: Padrões que identificam valores de data/competência (únicos cujos valores
#: distintos podem ser publicados sem risco de reidentificação).
_DATE_PATTERNS = ("date_br", "date_iso", "competencia_yyyymm", "mes_ano")

#: Nomes de coluna cujos extremos numéricos NUNCA são publicados: identificadores
#: e dinheiro são dados pessoais (matrícula + valor apontam para uma pessoa).
_SENSITIVE_NAME_HINTS = (
    "matric", "cpf", "cnpj", "nis", "pis", "pasep", "rg", "identidade", "ident",
    "nome", "servidor", "beneficiario", "registro",
    "remunera", "salario", "vencimento", "bruto", "liquido", "desconto",
    "provento", "gratifica", "adicional", "indeniza", "total", "valor",
)

_COMPETENCIA_NAME_HINTS = ("mes", "data", "competencia", "referencia", "ano", "date")

_NUM_SAMPLE_BYTES = 1 << 20


class InspectError(RuntimeError):
    """Arquivo não pôde ser inspecionado."""


# --------------------------------------------------------------------------- #
# Formato físico
# --------------------------------------------------------------------------- #

def _decodes_fully(path: Path, encoding: str, chunk_bytes: int = 4 << 20) -> bool:
    """True se o arquivo **inteiro** decodifica sem erro no encoding dado.

    A amostra de 1 MB não basta: há arquivos cujo primeiro byte inválido em
    cp1252 aparece depois disso (medido em 202206 e 202604).
    """
    decoder = codecs.getincrementaldecoder(encoding)(errors="strict")
    try:
        with path.open("rb") as fh:
            while chunk := fh.read(chunk_bytes):
                decoder.decode(chunk)
        decoder.decode(b"", True)
        return True
    except UnicodeDecodeError:
        return False


def count_undefined_cp1252(path: Path) -> int:
    """Quantos bytes do conjunto indefinido em cp1252 aparecem no arquivo."""
    undefined = (0x81, 0x8D, 0x8F, 0x90, 0x9D)
    total = 0
    with path.open("rb") as fh:
        while chunk := fh.read(8 << 20):
            for byte in undefined:
                total += chunk.count(bytes([byte]))
    return total


def detect_encoding(path: Path, sample_bytes: int = _NUM_SAMPLE_BYTES) -> tuple[str, str]:
    """Retorna ``(encoding, método)``; método: ``bom``/``strict-decode``/``fallback``.

    Valida o arquivo inteiro (não só a amostra): se cp1252 falhar em qualquer
    ponto, usa latin-1, que mapeia byte→codepoint sem perda (nunca ``replace``).
    """
    with path.open("rb") as fh:
        head = fh.read(sample_bytes)
    if not head:
        raise InspectError(f"Arquivo vazio: {path}")
    if head.startswith(codecs.BOM_UTF8):
        return "utf-8-sig", "bom"
    if _decodes_fully(path, "utf-8"):
        return "utf-8", "strict-decode"
    if _decodes_fully(path, "cp1252"):
        return "cp1252", "strict-decode"
    logger.warning(
        "Arquivo %s tem bytes indefinidos em cp1252; usando latin-1 sem perda.",
        path.name,
    )
    return "latin-1", "fallback"


def detect_delimiter(path: Path, encoding: str) -> str:
    """Delimitador = candidato mais frequente na primeira linha não-vazia."""
    with path.open("r", encoding=encoding, errors="replace") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                counts = {sep: stripped.count(sep) for sep in DELIMITER_CANDIDATES}
                best = max(counts, key=lambda s: counts[s])
                if counts[best] == 0:
                    raise InspectError(
                        f"Nenhum delimitador reconhecido na primeira linha de {path.name}"
                    )
                return best
    raise InspectError(f"Arquivo sem linhas: {path}")


def detect_line_terminator(path: Path) -> str:
    with path.open("rb") as fh:
        head = fh.read(65536)
    return "CRLF" if b"\r\n" in head else "LF"


def scan_structure(path: Path, delimiter: str) -> dict:
    """Varredura em bytes do arquivo bruto: linhas físicas, campos e aspas.

    Roda antes de qualquer parse e serve de evidência independente do Polars:
    se todas as linhas têm o mesmo número de campos, nenhum registro foi
    partido/truncado. Nenhum valor de campo é lido ou retornado.
    """
    delimiter_bytes = delimiter.encode("ascii")
    quote_bytes = b'"'
    field_counts: Counter[int] = Counter()
    blank_lines = 0
    physical_lines = 0
    quote_chars = 0
    quote_lines = 0

    with path.open("rb") as fh:
        for raw_line in fh:
            physical_lines += 1
            if raw_line.endswith(b"\r\n"):
                body = raw_line[:-2]
            elif raw_line.endswith(b"\n"):
                body = raw_line[:-1]
            else:
                body = raw_line
            if not body.strip():
                blank_lines += 1
                continue
            field_counts[body.count(delimiter_bytes) + 1] += 1
            quotes_in_line = body.count(quote_bytes)
            if quotes_in_line:
                quote_chars += quotes_in_line
                quote_lines += 1

    distribution = {str(count): lines for count, lines in sorted(field_counts.items())}
    return {
        "physical_lines": physical_lines,
        "blank_lines": blank_lines,
        "non_empty_lines": physical_lines - blank_lines,
        "field_count_distribution": distribution,
        "distinct_field_counts": len(field_counts),
        "ragged": len(field_counts) > 1,
        "double_quote_chars": quote_chars,
        "double_quote_lines": quote_lines,
    }


def _looks_like_header(fields: list[str]) -> bool:
    """Heurística: nenhuma célula da 1ª linha é puramente numérica → cabeçalho."""
    numeric = re.compile(r"^-?[\d.,\s]+$")
    return not any(numeric.fullmatch(f.strip()) for f in fields if f.strip())


def transcode_to_utf8(
    src: Path, dst: Path, encoding: str, *, drop_blank_lines: bool = True
) -> dict:
    """Cópia de leitura em UTF-8, sem linhas em branco.

    - Linhas vazias/só espaços são removidas e contadas: o Polars as contaria
      como registros nulos (medido: até 385 por arquivo na fonte).
    - Decodifica em modo **estrito**; se houver byte inválido, refaz com
      ``errors="replace"`` e sinaliza ``replacement_used=True`` para que a
      inspeção marque ``integrity_ok=false`` — nunca em silêncio.
    """

    def _copy(errors: str) -> int:
        blank = 0
        with src.open("r", encoding=encoding, errors=errors, newline="") as fin, \
                dst.open("w", encoding="utf-8", newline="") as fout:
            for line in fin:
                if drop_blank_lines and not line.strip():
                    blank += 1
                    continue
                fout.write(line)
        return blank

    try:
        blank = _copy("strict")
        return {"replacement_used": False, "blank_lines_removed": blank}
    except UnicodeDecodeError:
        logger.warning(
            "Transcode %s: byte invalido em %s; refazendo com replacement.",
            src.name, encoding,
        )
        dst.unlink(missing_ok=True)
        blank = _copy("replace")
        return {"replacement_used": True, "blank_lines_removed": blank}


# --------------------------------------------------------------------------- #
# Inspeção principal
# --------------------------------------------------------------------------- #

def inspect_csv(
    path: Path | str,
    *,
    competencia: str | None = None,
    tmp_dir: Path | None = None,
    keep_tmp: bool = False,
    quote_char: str | None = None,
    base_dir: Path | None = None,
) -> dict:
    """Inspeciona um CSV e retorna o payload de metadados agregados.

    ``quote_char=None`` (padrão) desabilita o quoting — formato da fonte oficial.
    Passe ``'"'`` para arquivos que realmente usam campos citados.
    ``base_dir`` (normalmente ``data/``) faz o JSON guardar o caminho relativo,
    em vez do caminho absoluto com o nome do usuário do Windows.
    """
    path = Path(path)
    if not path.exists():
        raise InspectError(f"Arquivo não encontrado: {path}")

    encoding, encoding_method = detect_encoding(path)
    delimiter = detect_delimiter(path, encoding)
    line_terminator = detect_line_terminator(path)
    structure = scan_structure(path, delimiter)
    size_bytes = path.stat().st_size
    sha256 = sha256_file(path)

    with path.open("r", encoding=encoding, errors="replace") as fh:
        first_line = next((line for line in fh if line.strip()), "")
    has_header = _looks_like_header(first_line.rstrip("\r\n").split(delimiter))

    transcoded: Path | None = None
    transcode_flags: dict = {"replacement_used": False, "blank_lines_removed": 0}
    undefined_bytes = count_undefined_cp1252(path) if encoding == "latin-1" else 0
    # A cópia de leitura serve para UTF-8 quando há linhas em branco a remover.
    needs_copy = encoding != "utf-8" or structure["blank_lines"] > 0
    if not needs_copy:
        utf8_path = path
    else:
        base_tmp = Path(tmp_dir) if tmp_dir else Path(tempfile.gettempdir())
        base_tmp.mkdir(parents=True, exist_ok=True)
        transcoded = base_tmp / f".inspect_{path.stem}_{sha256[:8]}.utf8.csv"
        transcode_flags = transcode_to_utf8(path, transcoded, encoding)
        utf8_path = transcoded

    try:
        return _inspect_utf8(
            utf8_path,
            source_path=path,
            competencia=competencia,
            encoding=encoding,
            encoding_method=encoding_method,
            delimiter=delimiter,
            line_terminator=line_terminator,
            has_header=has_header,
            size_bytes=size_bytes,
            sha256=sha256,
            structure=structure,
            quote_char=quote_char,
            transcode_flags=transcode_flags,
            undefined_cp1252_bytes=undefined_bytes,
            base_dir=base_dir,
        )
    finally:
        if transcoded is not None and not keep_tmp:
            transcoded.unlink(missing_ok=True)


def _read_frames(
    utf8_path: Path,
    delimiter: str,
    notes: list[str],
    *,
    quote_char: str | None = None,
    has_header: bool = True,
) -> tuple[pl.DataFrame, pl.DataFrame, dict]:
    """Lê o arquivo duas vezes (tipos inferidos e texto) e sinaliza truncamento.

    Retorna ``(df_strict, df_text, flags)``. ``truncate_ragged_lines`` só é usado
    como último recurso e sempre deixa registro em ``flags``/``notes`` — nunca de
    forma silenciosa.
    """
    flags = {"strict_inference_ok": True, "truncate_ragged_lines_used": False}
    common = {
        "separator": delimiter,
        "infer_schema_length": None,
        "try_parse_dates": False,
        "quote_char": quote_char,
        "has_header": has_header,
    }
    try:
        df_strict = pl.read_csv(utf8_path, **common)
    except Exception as exc:  # noqa: BLE001 — mensagem pode conter valores; só o tipo vai ao JSON
        flags["strict_inference_ok"] = False
        notes.append(
            f"Inferência estrita de tipos falhou ({type(exc).__name__}); "
            "schema estrito indisponível. Ver logs locais para o detalhe."
        )
        # Nunca logar str(exc): o Polars cita o token que falhou (valor de célula).
        logger.warning(
            "Inferência estrita falhou em %s (%s).", utf8_path.name, type(exc).__name__
        )
        try:
            df_strict = pl.read_csv(utf8_path, **common, truncate_ragged_lines=True)
            flags["truncate_ragged_lines_used"] = True
            notes.append(
                "INTEGRIDADE: leitura com truncate_ragged_lines=True "
                "(há linhas com número de campos inconsistente; conteúdo pode ter sido truncado)."
            )
        except Exception as exc2:  # noqa: BLE001
            logger.warning(
                "Fallback estrito também falhou em %s (%s).",
                utf8_path.name, type(exc2).__name__,
            )
            df_strict = pl.DataFrame()

    text_kwargs = {
        "separator": delimiter,
        "infer_schema": False,
        "empty_string_is_null": False,
        "quote_char": quote_char,
        "has_header": has_header,
    }
    try:
        df_text = pl.read_csv(utf8_path, **text_kwargs)
    except Exception as exc:  # noqa: BLE001
        try:
            df_text = pl.read_csv(utf8_path, **text_kwargs, truncate_ragged_lines=True)
            flags["truncate_ragged_lines_used"] = True
            notes.append(
                "INTEGRIDADE: leitura textual com truncate_ragged_lines=True "
                "(linhas malformadas podem ter sido truncadas)."
            )
        except Exception as exc2:  # noqa: BLE001
            raise InspectError(
                f"Leitura do arquivo falhou ({type(exc2).__name__}); arquivo pode ter "
                "linhas malformadas além do suportado."
            ) from exc
    return df_strict, df_text, flags


def _column_stats(df_text: pl.DataFrame, df_strict: pl.DataFrame) -> list[dict]:
    """Estatísticas agregadas por coluna (nenhum valor de linha é exposto).

    Extremos numéricos só são publicados para colunas que **não** sejam
    identificadoras nem monetárias: `numeric_min/max` de matrícula ou de
    remuneração apontam para uma pessoa (matrícula + valor = reidentificação).
    """
    n_rows = df_text.height
    columns: list[dict] = []
    for index, name in enumerate(df_text.columns):
        col = df_text[name]
        non_empty_mask = col.is_not_null() & (col != "")
        non_empty = int(non_empty_mask.sum())
        null_count = int(col.is_null().sum())
        empty_count = int((col.fill_null("") == "").sum()) - null_count
        lengths = col.str.len_chars()
        normalized = _normalize_name(name)
        synthetic = bool(re.fullmatch(r"column_\d+", name))
        sensitive = synthetic or any(hint in normalized for hint in _SENSITIVE_NAME_HINTS)
        stats: dict = {
            "index": index,
            "name": name,
            "inferred_type": str(df_strict.schema[name]) if name in df_strict.columns else None,
            "null_count": null_count,
            "empty_string_count": max(empty_count, 0),
            "missing_count": n_rows - non_empty,
            "missing_rate": round((n_rows - non_empty) / n_rows, 6) if n_rows else None,
            "unique_count": int(col.n_unique()),
            "min_length": int(lengths.min()) if lengths.min() is not None else None,
            "max_length": int(lengths.max()) if lengths.max() is not None else None,
            "patterns": {},
            "numeric_min": None,
            "numeric_max": None,
            "numeric_extremes_suppressed": sensitive,
        }
        for key, pattern in VALUE_PATTERNS.items():
            matched = int(col.str.contains(pattern).fill_null(False).sum())
            stats["patterns"][key] = round(matched / non_empty, 6) if non_empty else None
        if not sensitive and name in df_strict.columns:
            dtype = df_strict.schema[name]
            if dtype.is_numeric():
                stats["numeric_min"] = _jsonable(df_strict[name].min())
                stats["numeric_max"] = _jsonable(df_strict[name].max())
        columns.append(stats)
    return columns


def _duplicate_stats(df_text: pl.DataFrame) -> dict:
    """Duplicidades exatas de linha (todas as colunas iguais)."""
    duplicated_mask = df_text.is_duplicated()
    rows_involved = int(duplicated_mask.sum())
    groups = 0
    if rows_involved:
        groups = df_text.filter(duplicated_mask).unique().height
    return {
        "rows_involved": rows_involved,
        "groups": groups,
        "redundant_rows": rows_involved - groups,
    }


def _normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _competencia_from_value(value: str) -> str | None:
    """Converte '11/2021', '2021-11', '202111', '2021-11-01' → 'YYYYMM'."""
    value = (value or "").strip()
    for pattern, transform in (
        (r"^(\d{2})[/-](\d{4})$", lambda m: m.group(2) + m.group(1)),
        (r"^(\d{4})[/-](\d{2})", lambda m: m.group(1) + m.group(2)),
        (r"^(\d{6})$", lambda m: m.group(1)),
    ):
        match = re.match(pattern, value)
        if match:
            candidate = transform(match)
            if 1 <= int(candidate[4:]) <= 12:
                return candidate
    return None


def _competencia_columns(df_text: pl.DataFrame, competencia: str | None) -> list[dict]:
    """Colunas cujo nome sugere data/competência + verificação de unicidade.

    Valores distintos só são publicados quando **todos** casam com um padrão de
    data/competência. A heurística de nome sozinha não basta: `PLANO` contém
    "ano" e `MESMA` contém "mes" — publicar seus valores vazaria texto livre.
    """
    date_regexes = [VALUE_PATTERNS[key] for key in _DATE_PATTERNS]
    results = []
    for name in df_text.columns:
        normalized = _normalize_name(name)
        if not any(hint in normalized for hint in _COMPETENCIA_NAME_HINTS):
            continue
        col = df_text[name]
        unique = col.unique().drop_nulls().sort().to_list()
        all_dates = bool(unique) and all(
            any(re.fullmatch(pattern, str(value).strip()) for pattern in date_regexes)
            for value in unique
        )
        info: dict = {
            "name": name,
            "unique_count": len(unique),
            "values_are_dates": all_dates,
            "matches_file_competencia": None,
        }
        if len(unique) <= 12 and all_dates:
            info["distinct_values"] = unique
        if competencia and len(unique) == 1 and all_dates:
            info["matches_file_competencia"] = _competencia_from_value(str(unique[0])) == competencia
        elif competencia and (len(unique) > 1 or not all_dates):
            info["matches_file_competencia"] = False
        results.append(info)
    return results


def _header_names_suspicious(names: list[str]) -> bool:
    """True se algum "nome de coluna" parece valor de dado (numérico/data)."""
    numeric = re.compile(r"^-?\d+(?:[.,]\d+)*$")
    date_like = re.compile(r"^\d{2}[/-]\d{2}[/-]\d{2,4}$|^\d{4}-\d{2}-\d{2}$")
    for name in names:
        stripped = name.strip()
        if not stripped:
            return True
        if numeric.fullmatch(stripped) or date_like.fullmatch(stripped):
            return True
        if len(stripped) > 64:
            return True
    return False


def _relative_path(path: Path, base_dir: Path | None) -> str:
    """Caminho relativo a ``base_dir`` quando possível (evita expor o usuário)."""
    if base_dir is None:
        return path.name
    try:
        return path.resolve().relative_to(Path(base_dir).resolve()).as_posix()
    except ValueError:
        return path.name


def _inspect_utf8(
    utf8_path: Path,
    *,
    source_path: Path,
    competencia: str | None,
    encoding: str,
    encoding_method: str,
    delimiter: str,
    line_terminator: str,
    has_header: bool,
    size_bytes: int,
    sha256: str,
    structure: dict,
    quote_char: str | None = None,
    transcode_flags: dict | None = None,
    undefined_cp1252_bytes: int = 0,
    base_dir: Path | None = None,
) -> dict:
    notes: list[str] = []
    transcode_flags = transcode_flags or {"replacement_used": False, "blank_lines_removed": 0}
    df_strict, df_text, flags = _read_frames(
        utf8_path, delimiter, notes, quote_char=quote_char, has_header=has_header
    )

    if not has_header:
        notes.append(
            "Primeira linha tratada como dado (sem cabeçalho); nomes de coluna são sintéticos."
        )
    header_suspect = has_header and _header_names_suspicious(list(df_text.columns))
    if header_suspect:
        notes.append(
            "INTEGRIDADE: cabeçalho suspeito — algum nome de coluna parece valor de dado."
        )

    if transcode_flags["replacement_used"]:
        notes.append(
            "INTEGRIDADE: transcode usou errors='replace' (byte inválido no encoding "
            "detectado); algum caractere pode ter sido alterado."
        )
    if transcode_flags.get("blank_lines_removed"):
        notes.append(
            f"{transcode_flags['blank_lines_removed']} linha(s) em branco removida(s) da "
            "cópia de leitura (o parser as contaria como registros nulos)."
        )
    if undefined_cp1252_bytes:
        notes.append(
            f"{undefined_cp1252_bytes} byte(s) indefinido(s) em cp1252 decodificado(s) como "
            "latin-1 (mapeamento byte→codepoint sem perda; caractere de controle na origem)."
        )

    if structure["ragged"]:
        notes.append(
            "INTEGRIDADE: linhas físicas com números de campos diferentes "
            f"({structure['field_count_distribution']}); comparar com as colunas lidas."
        )
    expected_fields = max(structure["field_count_distribution"], key=int)
    columns_match = len(df_text.columns) == int(expected_fields)
    if has_header and not columns_match:
        notes.append(
            f"Colunas lidas ({len(df_text.columns)}) != campos por linha detectados "
            f"({expected_fields}); possível efeito de delimitador dentro de campo."
        )
    if structure["double_quote_chars"]:
        notes.append(
            f"{structure['double_quote_chars']} aspas duplas em "
            f"{structure['double_quote_lines']} linha(s); leitura feita "
            + ("com quote_char=None (quoting desabilitado)." if quote_char is None
               else f"com quote_char={quote_char!r}.")
        )

    rows = df_text.height
    expected_rows = structure["non_empty_lines"] - (1 if has_header else 0)
    rows_match = rows == expected_rows
    if not rows_match:
        notes.append(
            f"INTEGRIDADE: {rows} registros lidos != {expected_rows} linhas de dados "
            "esperadas pela varredura estrutural."
        )

    checks = {
        "rows_match_structure": rows_match,
        "columns_match_structure": columns_match,
        "no_ragged_lines": not structure["ragged"],
        "no_truncation": not flags["truncate_ragged_lines_used"],
        "encoding_clean": not transcode_flags["replacement_used"],
        "header_plausible": not header_suspect,
    }

    return {
        "inspection_version": INSPECT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "tool_versions": {"python": sys.version.split()[0], "polars": pl.__version__},
        "file": {
            "path": _relative_path(source_path, base_dir),
            "name": source_path.name,
            "competencia": competencia,
            "sha256": sha256,
            "size_bytes": size_bytes,
        },
        "format": {
            "encoding": encoding,
            "encoding_method": encoding_method,
            "delimiter": delimiter,
            "line_terminator": line_terminator,
            "has_header": has_header,
            "byte_order_mark": encoding_method == "bom",
            "quote_char": quote_char,
            "quoting": "none" if quote_char is None else "standard",
        },
        "structure": structure,
        "rows": rows,
        "rows_expected": expected_rows,
        "columns": _column_stats(df_text, df_strict),
        "duplicates": _duplicate_stats(df_text),
        "competencia_columns": _competencia_columns(df_text, competencia),
        "strict_inference_ok": flags["strict_inference_ok"],
        "truncate_ragged_lines_used": flags["truncate_ragged_lines_used"],
        "integrity_checks": checks,
        "integrity_ok": all(checks.values()),
        "notes": notes,
    }


def _jsonable(value):
    if value is None or isinstance(value, (int, float, str, bool)):
        return value
    return str(value)


# --------------------------------------------------------------------------- #
# Persistência e comparação
# --------------------------------------------------------------------------- #

def save_inspection(payload: dict, metadata_dir: Path) -> Path:
    """Salva ``inspection_<YYYYMM>.json`` preservando a inspeção da versão anterior.

    Se já existe inspeção da mesma competência com **outro** sha256, ela é
    renomeada para ``inspection_<YYYYMM>_<sha8>.json`` antes de ser substituída —
    assim a inspeção segue a mesma política de versionamento do arquivo bruto.
    """
    metadata_dir.mkdir(parents=True, exist_ok=True)
    competencia = payload.get("file", {}).get("competencia")
    raw_key = str(competencia or Path(payload["file"]["name"]).stem)
    key = raw_key if re.fullmatch(r"\d{6}", raw_key) else re.sub(r"[^A-Za-z0-9_-]", "_", raw_key)
    out_path = metadata_dir / f"inspection_{key}.json"
    previous_sha = None
    if out_path.exists():
        try:
            with out_path.open("r", encoding="utf-8") as fh:
                previous_sha = json.load(fh).get("file", {}).get("sha256")
        except (OSError, json.JSONDecodeError):
            previous_sha = None
    current_sha = payload.get("file", {}).get("sha256")
    if previous_sha and current_sha and previous_sha != current_sha:
        archived = metadata_dir / f"inspection_{key}_{previous_sha[:8]}.json"
        out_path.replace(archived)
    tmp = out_path.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    tmp.replace(out_path)
    return out_path


def compare_inspections(payload_a: dict, payload_b: dict) -> dict:
    """Comparação estrutural entre duas inspeções (A mais antiga, B mais nova)."""
    cols_a = {c["name"]: c for c in payload_a.get("columns", [])}
    cols_b = {c["name"]: c for c in payload_b.get("columns", [])}
    only_a = sorted(set(cols_a) - set(cols_b))
    only_b = sorted(set(cols_b) - set(cols_a))
    common = [name for name in cols_a if name in cols_b]
    dtype_changes = [
        {"column": name, "a": cols_a[name]["inferred_type"], "b": cols_b[name]["inferred_type"]}
        for name in sorted(common)
        if cols_a[name]["inferred_type"] != cols_b[name]["inferred_type"]
    ]
    order_a = [c["name"] for c in payload_a.get("columns", [])]
    order_b = [c["name"] for c in payload_b.get("columns", [])]
    same_order = [n for n in order_a if n in set(order_b)] == [n for n in order_b if n in set(order_a)]
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "competencia_a": payload_a.get("file", {}).get("competencia"),
        "competencia_b": payload_b.get("file", {}).get("competencia"),
        "sha256_a": payload_a.get("file", {}).get("sha256"),
        "sha256_b": payload_b.get("file", {}).get("sha256"),
        "row_counts": {
            "a": payload_a.get("rows"),
            "b": payload_b.get("rows"),
        },
        "format_a": payload_a.get("format"),
        "format_b": payload_b.get("format"),
        "structure": {
            "a": payload_a.get("structure"),
            "b": payload_b.get("structure"),
        },
        "integrity_ok": {
            "a": payload_a.get("integrity_ok"),
            "b": payload_b.get("integrity_ok"),
        },
        "columns_only_in_a": only_a,
        "columns_only_in_b": only_b,
        "common_columns": sorted(common),
        "common_columns_same_order": same_order,
        "dtype_changes": dtype_changes,
        "duplicates": {
            "a": payload_a.get("duplicates"),
            "b": payload_b.get("duplicates"),
        },
        "competencia_columns": {
            "a": payload_a.get("competencia_columns"),
            "b": payload_b.get("competencia_columns"),
        },
    }


def save_comparison(comparison: dict, metadata_dir: Path) -> Path:
    metadata_dir.mkdir(parents=True, exist_ok=True)
    out_path = (
        metadata_dir
        / f"inspection_compare_{comparison['competencia_a']}_vs_{comparison['competencia_b']}.json"
    )
    tmp = out_path.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(comparison, fh, ensure_ascii=False, indent=2)
    tmp.replace(out_path)
    return out_path


def inspect_from_registry(
    conn: sqlite3.Connection,
    settings: Settings,
    competencias: list[str] | None = None,
    tmp_dir: Path | None = None,
) -> list[dict]:
    """Inspeciona os arquivos baixados registrados no banco operacional.

    O temporário do transcode fica em ``data/tmp`` por padrão (dado pessoal não
    deve passar pelo ``%TEMP%`` do sistema) e o JSON guarda caminho relativo a
    ``data/``. Um arquivo problemático não interrompe os demais.
    """
    payloads: list[dict] = []
    base_tmp = Path(tmp_dir) if tmp_dir else settings.data_dir / "tmp"
    rows = registry.list_files(conn)
    for row in rows:
        competencia = str(row["competencia"])
        if competencias and competencia not in competencias:
            continue
        if row["status"] not in ("downloaded", "updated", "unchanged") or not row["path"]:
            logger.warning(
                "Competência %s não inspecionável (status=%s); execute 'update' antes.",
                competencia, row["status"],
            )
            continue
        path = resolve_stored(settings, str(row["path"]))
        if not path.exists():
            logger.warning("Arquivo registrado ausente em disco: %s (competência %s)", path, competencia)
            continue
        logger.info("Inspecionando %s (%s, %d bytes)...", path.name, competencia, path.stat().st_size)
        try:
            payload = inspect_csv(
                path,
                competencia=competencia,
                tmp_dir=base_tmp,
                base_dir=settings.data_dir,
            )
        except InspectError as exc:
            logger.error("Inspeção falhou para %s: %s", path.name, exc)
            payloads.append(
                {
                    "file": {"name": path.name, "competencia": competencia, "path": _relative_path(path, settings.data_dir)},
                    "rows": None,
                    "columns": [],
                    "duplicates": {},
                    "notes": [f"FALHA DE INSPEÇÃO: {exc}"],
                    "integrity_ok": False,
                    "inspection_failed": True,
                }
            )
            continue
        payload["file"]["registry_sha256"] = row["sha256"]
        payload["file"]["registry_size_bytes"] = row["size_bytes"]
        if row["sha256"] and row["sha256"] != payload["file"]["sha256"]:
            payload["notes"].append(
                "INTEGRIDADE: sha256 do arquivo em disco difere do registrado no banco — "
                "reexecute o update."
            )
            payload.setdefault("integrity_checks", {})["sha_matches_registry"] = False
            payload["integrity_ok"] = False
            logger.warning("Hash divergente entre disco e banco para %s", path.name)
        if row["size_bytes"] and int(row["size_bytes"]) != payload["file"]["size_bytes"]:
            payload["notes"].append(
                "INTEGRIDADE: tamanho em disco difere do registrado no banco."
            )
            payload.setdefault("integrity_checks", {})["size_matches_registry"] = False
            payload["integrity_ok"] = False
        save_inspection(payload, settings.metadata_dir)
        payloads.append(payload)
    return payloads


__all__ = [
    "INSPECT_VERSION",
    "InspectError",
    "compare_inspections",
    "detect_delimiter",
    "detect_encoding",
    "detect_line_terminator",
    "inspect_csv",
    "inspect_from_registry",
    "save_comparison",
    "save_inspection",
    "scan_structure",
    "transcode_to_utf8",
]
