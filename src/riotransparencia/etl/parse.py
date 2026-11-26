"""Raw → staging: leitura estrita, tipagem decimal e flags locais.

Layout (DATA_MODEL §10):

    data/processed/staging/competencia=<YYYYMM>/sha=<sha8>/registros.parquet
    data/processed/staging/competencia=<YYYYMM>/sha=<sha8>/meta.json

Garantias:

- 1 linha de dados do CSV = 1 linha do staging; ordem de origem preservada;
- ``source_line`` é a linha **física** (cabeçalho = 1), base da identidade do
  registro junto do SHA-256 do arquivo (D024);
- ``matricula`` permanece **texto**, com zeros à esquerda (D044);
- valores monetários em ``Decimal(14, 2)`` *e* o texto bruto ao lado, para
  auditoria do parsing;
- ``matricula_formato_invalido`` é flag local (não bloqueia); ``aspa_literal``
  registra aspas literais (fonte sem quoting);
- ``dup_*``, ``registros_na_chave`` e ``desvio`` **não** entram no staging: os
  dois primeiros exigem contexto do arquivo inteiro (calculados no build) e os
  últimos são derivados locais (calculados em view).

Invariantes fail-closed (D008, DATA_MODEL §16.3):

1. cabeçalho exatamente igual ao canônico, 10 colunas na ordem;
2. toda linha não vazia tem 10 campos;
3. linhas lidas == linhas não vazias − cabeçalho == linhas físicas −
   cabeçalho − linhas em branco (D045: branco não é registro);
4. nenhum campo obrigatório vazio;
5. 100% dos valores monetários casam ``^\\d+,\\d{2}$`` — exceto
   ``REMUNERAÇÃO LÍQUIDA``, que aceita ``^-\\d+,\\d{2}$`` por medição (10.349
   linhas negativas em 17,3 M; ver ``MONEY_COLUMNS_ALLOW_NEGATIVE``). Qualquer
   outro formato falha.

Violação ⇒ ``StagingError`` com agregados no ``detalhes``; a competência não é
publicada e nenhum valor de linha entra na mensagem.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import polars as pl

from riotransparencia.etl.canonical import (
    MATRICULA_RE,
    SourceData,
    atomic_write_bytes,
    money_pattern,
    read_source,
    replace_with_retry,
    sha256_file,
)
from riotransparencia.etl.errors import StagingError
from riotransparencia.etl.versions import (
    MONEY_COLUMNS,
    MONEY_COLUMNS_ALLOW_NEGATIVE,
    SOURCE_TO_STAGING,
    STAGING_SCHEMA_VERSION,
)

STAGING_FILENAME = "registros.parquet"
STAGING_META_FILENAME = "meta.json"

#: Colunas obrigatórias (todas as 10 de origem, já renomeadas).
REQUIRED_COLUMNS: tuple[str, ...] = tuple(internal for _, internal in SOURCE_TO_STAGING)


@dataclass(frozen=True)
class ParseResult:
    """Resultado do parse de uma competência (1 linha de origem = 1 linha)."""

    competencia: str
    arquivo_nome: str
    arquivo_sha256: str
    staging_path: Path
    rows: int
    physical_lines: int
    blank_lines: int
    encoding: str
    encoding_method: str
    schema_fingerprint: str
    money_rates: dict[str, float]
    duration_ms: int
    liquido_negativo: int = 0
    reused: bool = False
    warnings: tuple[str, ...] = field(default_factory=tuple)


def staging_dir(staging_root: Path, competencia: str, sha256: str) -> Path:
    """Diretório de staging endereçado pelo conteúdo (SHA-256 do arquivo)."""
    return Path(staging_root) / f"competencia={competencia}" / f"sha={sha256[:8]}"


def _money_match_rates(frame: pl.DataFrame) -> tuple[dict[str, float], dict[str, int]]:
    rates: dict[str, float] = {}
    invalid: dict[str, int] = {}
    total = frame.height
    for raw_column, _typed in MONEY_COLUMNS:
        pattern = money_pattern(
            raw_column, allow_negative=raw_column in MONEY_COLUMNS_ALLOW_NEGATIVE
        )
        matched = int(frame[raw_column].str.contains(pattern).fill_null(False).sum())
        invalid[raw_column] = total - matched
        rates[raw_column] = round(matched / total, 6) if total else 0.0
    return rates, invalid


def _empty_counts(frame: pl.DataFrame) -> dict[str, int]:
    """Campos vazios por coluna (nunca valores, apenas contagens)."""
    return {
        column: int((frame[column] == "").fill_null(True).sum())
        for column in REQUIRED_COLUMNS
    }


def _read_frame(source: SourceData) -> pl.DataFrame:
    """Leitura tabular estrita: tudo String, sem quoting, sem inferência."""
    text = "\n".join(source.data_lines)
    try:
        frame = pl.read_csv(
            io.StringIO(text),
            separator=";",
            has_header=False,
            infer_schema=False,
            empty_string_is_null=False,
            quote_char=None,
            new_columns=list(REQUIRED_COLUMNS),
        )
    except Exception as exc:  # noqa: BLE001 — a mensagem do Polars pode citar célula
        raise StagingError(
            "leitura tabular falhou "
            f"({type(exc).__name__}); detalhe suprimido por privacidade"
        ) from None
    if frame.height != len(source.data_lines):
        raise StagingError(
            "contagem de linhas divergente entre a varredura e a leitura tabular",
            detalhes={
                "linhas_esperadas": len(source.data_lines),
                "linhas_lidas": frame.height,
            },
        )
    if frame.width != len(REQUIRED_COLUMNS):
        raise StagingError(
            "número de colunas diferente de 10 após a leitura tabular",
            detalhes={"colunas_lidas": frame.width},
        )
    return frame


def _typed_frame(source: SourceData, frame: pl.DataFrame, *, competencia: str, sha256: str,
                 arquivo_nome: str) -> pl.DataFrame:
    """Aplica linhagem, flags locais e conversão decimal do staging."""
    frame = frame.with_columns(
        pl.Series("source_line", source.source_lines, dtype=pl.Int32),
        pl.lit(int(competencia)).cast(pl.Int32).alias("competencia"),
        pl.lit(sha256).alias("arquivo_sha256"),
        pl.lit(arquivo_nome).alias("arquivo_nome"),
    )
    # aspa_literal: a fonte não usa quoting; aspas viram texto literal (D008).
    text_columns = ["nome", "sigla_ua", "tipo_folha"]
    frame = frame.with_columns(
        pl.any_horizontal(
            [pl.col(column).str.contains('"', literal=True) for column in text_columns]
        ).alias("aspa_literal"),
        (~pl.col("matricula_raw").str.contains(MATRICULA_RE.pattern)).alias(
            "matricula_formato_invalido"
        ),
        pl.col("matricula_raw").alias("matricula"),
    )
    for raw_column, typed_column in MONEY_COLUMNS:
        try:
            frame = frame.with_columns(
                pl.col(raw_column)
                .str.replace(",", ".", literal=True)
                .cast(pl.Decimal(14, 2))
                .alias(typed_column)
            )
        except Exception as exc:  # noqa: BLE001 — não propagar mensagem com valor
            raise StagingError(
                f"conversão decimal falhou na coluna {typed_column} ({type(exc).__name__})"
            ) from None
    return frame


def staging_column_order() -> list[str]:
    """Ordem estável das colunas do staging (base do schema fingerprint)."""
    return [
        "competencia",
        "source_line",
        "arquivo_sha256",
        "arquivo_nome",
        *REQUIRED_COLUMNS,
        "matricula",
        *(typed for _raw, typed in MONEY_COLUMNS),
        "matricula_formato_invalido",
        "aspa_literal",
    ]


def schema_fingerprint(frame: pl.DataFrame) -> str:
    """Hash de nomes + tipos na ordem (detecta drift de staging)."""
    payload = "|".join(f"{name}:{frame.schema[name]}" for name in frame.columns)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _write_parquet_atomic(frame: pl.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{time.time_ns()}")
    try:
        frame.write_parquet(
            tmp,
            compression="zstd",
            compression_level=3,
            row_group_size=131072,
        )
        replace_with_retry(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _load_reusable(
    *, competencia: str, sha256: str, directory: Path
) -> ParseResult | None:
    """Reaproveita staging já validado para o mesmo SHA e versão de schema."""
    parquet = directory / STAGING_FILENAME
    meta_path = directory / STAGING_META_FILENAME
    if not parquet.exists() or not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (
        meta.get("competencia") != competencia
        or meta.get("arquivo_sha256") != sha256
        or meta.get("staging_schema_version") != STAGING_SCHEMA_VERSION
    ):
        return None
    return ParseResult(
        competencia=competencia,
        arquivo_nome=str(meta["arquivo_nome"]),
        arquivo_sha256=sha256,
        staging_path=parquet,
        rows=int(meta["rows"]),
        physical_lines=int(meta["physical_lines"]),
        blank_lines=int(meta["blank_lines"]),
        encoding=str(meta["encoding"]),
        encoding_method=str(meta["encoding_method"]),
        schema_fingerprint=str(meta["schema_fingerprint"]),
        money_rates=dict(meta.get("money_rates", {})),
        duration_ms=0,
        liquido_negativo=int(meta.get("liquido_negativo", 0)),
        reused=True,
    )


def parse_competencia(
    *,
    competencia: str,
    raw_path: Path,
    sha256: str,
    staging_root: Path,
    reuse: bool = True,
) -> ParseResult:
    """Converte um CSV bruto em staging tipado, com validação fail-closed.

    Não verifica o SHA do arquivo em disco: isso é responsabilidade do
    orquestrador (``etl.run``), que compara com o registro do SQLite antes de
    chamar o parse.
    """
    started = time.perf_counter()
    directory = staging_dir(staging_root, competencia, sha256)
    if reuse:
        cached = _load_reusable(competencia=competencia, sha256=sha256, directory=directory)
        if cached is not None:
            return cached

    # A competência vem do nome do arquivo (registro); o nome é conferido para
    # impedir que um arquivo de outra competência seja processado por engano.
    named = re.fullmatch(r"ArquivoTC(\d{6})\.csv", Path(raw_path).name)
    if named and named.group(1) != competencia:
        raise StagingError(
            "nome do arquivo não corresponde à competência registrada",
            detalhes={"competencia": competencia, "arquivo": Path(raw_path).name},
        )

    source = read_source(Path(raw_path))
    frame = _read_frame(source)

    empties = _empty_counts(frame)
    if any(empties.values()):
        raise StagingError(
            "campo obrigatório vazio",
            detalhes={"campos_vazios_por_coluna": {k: v for k, v in empties.items() if v}},
        )

    rates, invalid = _money_match_rates(frame)
    negative_liquido = int(frame["liquido_raw"].str.starts_with("-").fill_null(False).sum())
    if any(invalid.values()):
        raise StagingError(
            "valor monetário fora do padrão esperado "
            "(\\d+,\\d{2}; líquido aceita -\\d+,\\d{2})",
            detalhes={
                "valores_invalidos_por_coluna": {k: v for k, v in invalid.items() if v},
                "taxa_conformidade": rates,
            },
        )

    typed = _typed_frame(
        source,
        frame,
        competencia=competencia,
        sha256=sha256,
        arquivo_nome=Path(raw_path).name,
    )
    typed = typed.select(staging_column_order())
    fingerprint = schema_fingerprint(typed)

    parquet = directory / STAGING_FILENAME
    _write_parquet_atomic(typed, parquet)

    duration_ms = int((time.perf_counter() - started) * 1000)
    meta = {
        "staging_schema_version": STAGING_SCHEMA_VERSION,
        "competencia": competencia,
        "arquivo_nome": Path(raw_path).name,
        "arquivo_sha256": sha256,
        "rows": typed.height,
        "physical_lines": source.physical_lines,
        "blank_lines": source.blank_lines,
        "non_empty_lines": source.physical_lines - source.blank_lines,
        "fields_per_line": {str(k): v for k, v in sorted(source.field_counts.items())},
        "encoding": source.encoding,
        "encoding_method": source.encoding_method,
        "schema_fingerprint": fingerprint,
        "columns": [f"{name}:{typed.schema[name]}" for name in typed.columns],
        "money_rates": rates,
        "liquido_negativo": negative_liquido,
        "matriculas_formato_invalido": int(typed["matricula_formato_invalido"].sum()),
        "aspas_literais": int(typed["aspa_literal"].sum()),
        "parquet_sha256": sha256_file(parquet),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "duration_ms": duration_ms,
    }
    atomic_write_bytes(
        directory / STAGING_META_FILENAME,
        json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"),
    )

    warnings: list[str] = []
    if meta["matriculas_formato_invalido"]:
        warnings.append(
            f"{meta['matriculas_formato_invalido']} matrícula(s) fora do padrão de dígitos "
            "(preservada(s) e marcada(s) em matricula_formato_invalido)"
        )
    if source.blank_lines:
        warnings.append(f"{source.blank_lines} linha(s) em branco ignorada(s) (D045)")
    if source.encoding == "latin-1":
        warnings.append(
            "bytes indefinidos em cp1252: decodificado em latin-1 sem perda (D045)"
        )
    if meta["aspas_literais"]:
        warnings.append(
            f"{meta['aspas_literais']} linha(s) com aspas literais (fonte sem quoting)"
        )
    if negative_liquido:
        warnings.append(
            f"{negative_liquido} valor(es) de REMUNERAÇÃO LÍQUIDA negativo(s) "
            "(exceção medida na fonte; preservado e reportado, nunca corrigido)"
        )

    return ParseResult(
        competencia=competencia,
        arquivo_nome=Path(raw_path).name,
        arquivo_sha256=sha256,
        staging_path=parquet,
        rows=typed.height,
        physical_lines=source.physical_lines,
        blank_lines=source.blank_lines,
        encoding=source.encoding,
        encoding_method=source.encoding_method,
        schema_fingerprint=fingerprint,
        money_rates=rates,
        duration_ms=duration_ms,
        liquido_negativo=negative_liquido,
        warnings=tuple(warnings),
    )


__all__ = [
    "STAGING_FILENAME",
    "STAGING_META_FILENAME",
    "ParseResult",
    "parse_competencia",
    "schema_fingerprint",
    "staging_column_order",
    "staging_dir",
]
