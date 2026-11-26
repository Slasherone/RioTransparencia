"""Base sintética compartilhada pelos testes da Fase 6 (analytics).

Nenhum dado real entra aqui: as linhas são inventadas e servem para conferir
contagens, somas e limites à mão. O helper monta a base pelo próprio pipeline
ETL (SQLite de registro + Parquet + views), exatamente como a API consome.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from riotransparencia.core.config import Settings
from riotransparencia.etl.canonical import sha256_file
from riotransparencia.etl.run import build
from riotransparencia.etl.versions import CANONICAL_COLUMNS
from riotransparencia.ingest import registry

HEADER = ";".join(CANONICAL_COLUMNS)

NOME_1 = "PESSOA_SINTETICA_01"
NOME_2 = "PESSOA_SINTETICA_02"
NOME_3 = "PESSOA_SINTETICA_03"
NOME_4 = "PESSOA_SINTETICA_04"
NOME_5 = "PESSOA_SINTETICA_05"
NOME_6 = "PESSOA_SINTETICA_06"
NOME_7 = "PESSOA_SINTETICA_07"
NOME_8 = "PESSOA_SINTETICA_08"
NOME_9 = "PESSOA_SINTETICA_09"
NOME_10 = "PESSOA_SINTETICA_10"
NOME_11 = "PESSOA_SINTETICA_11"
NOME_12 = "PESSOA_SINTETICA_12"
NOME_13 = "PESSOA_SINTETICA_13"
NOME_14 = "PESSOA_SINTETICA_14"


def linha(
    nome: str,
    matricula: str,
    sigla_ua: str,
    tipo_folha: str,
    bruto: str,
    liquido: str | None = None,
    *,
    prev: str = "0,00",
    ir: str = "0,00",
    outros: str = "0,00",
    teto: str = "0,00",
) -> tuple[str, ...]:
    """Monta a tupla das 10 colunas oficiais, na ordem da fonte."""
    return (
        nome,
        matricula,
        sigla_ua,
        tipo_folha,
        bruto,
        prev,
        ir,
        outros,
        teto,
        bruto if liquido is None else liquido,
    )


# 202512 — uma linha para conferir que 2025 NÃO é presumido no teto.
# 202601 — base de supersalários/teto: 5 NORMAL + 1 PREVNORMAL (outro conjunto).
# 202602/202603 — série de m1, múltiplos vínculos e recorrência.
# 202604 — série com outlier IQR calculável à mão (100.000 contra 1.000..5.000).
DATASET: tuple[tuple[str, list[tuple[str, ...]]], ...] = (
    (
        "202512",
        [
            linha(NOME_1, "00010001", "UA/A", "NORMAL", "20000,00"),
        ],
    ),
    (
        "202601",
        [
            linha(NOME_1, "00010001", "UA/A", "NORMAL", "25000,00"),
            linha(
                NOME_2,
                "00010002",
                "UA/B",
                "NORMAL",
                "35000,00",
                liquido="34000,00",
                teto="1000,00",
            ),
            linha(
                NOME_3,
                "00010003",
                "UA/A",
                "NORMAL",
                "45000,00",
                liquido="40000,00",
                teto="5000,00",
            ),
            linha(NOME_4, "00010004", "UA/C", "NORMAL", "59000,00"),
            linha(NOME_5, "00010005", "UA/A", "NORMAL", "10000,00"),
            linha(NOME_6, "00010006", "UA/A", "PREVNORMAL", "30000,00"),
        ],
    ),
    (
        "202602",
        [
            linha(NOME_1, "00010001", "UA/A", "NORMAL", "22000,00"),
            linha(NOME_2, "00010002", "UA/B", "NORMAL", "31000,00"),
            linha(NOME_7, "00010007", "UA/A", "NORMAL", "15000,00"),
            linha(NOME_8, "00010008", "UA/A", "NORMAL", "50000,00"),
        ],
    ),
    (
        "202603",
        [
            linha(NOME_1, "00010001", "UA/B", "NORMAL", "19000,00"),
            linha(NOME_2, "00010002", "UA/B", "NORMAL", "32000,00"),
            linha(NOME_4, "00010004", "UA/C", "NORMAL", "60000,00"),
        ],
    ),
    (
        "202604",
        [
            linha(NOME_9, "00010009", "UA/A", "NORMAL", "1000,00"),
            linha(NOME_10, "00010010", "UA/A", "NORMAL", "2000,00"),
            linha(NOME_11, "00010011", "UA/A", "NORMAL", "3000,00"),
            linha(NOME_12, "00010012", "UA/A", "NORMAL", "4000,00"),
            linha(NOME_13, "00010013", "UA/A", "NORMAL", "5000,00"),
            linha(NOME_8, "00010008", "UA/A", "NORMAL", "100000,00"),
        ],
    ),
    (
        # Duas linhas com a mesma chave (matrícula, UA, tipo): chave múltipla
        # preservada, sem consolidação; ambas abaixo da faixa base.
        "202605",
        [
            linha(NOME_14, "00010014", "UA/D", "NORMAL", "1000,00"),
            linha(NOME_14, "00010014", "UA/D", "NORMAL", "2000,00"),
        ],
    ),
)


def _write_csv(path: Path, rows: list[tuple[str, ...]]) -> Path:
    lines = [HEADER, *(";".join(row) for row in rows)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))
    return path


def criar_base(
    settings: Settings, dataset: tuple[tuple[str, list[tuple[str, ...]]], ...] = DATASET
) -> None:
    """Cria CSV sintético, registra no SQLite e publica os Parquet via ETL."""
    settings.ensure_dirs()
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    try:
        registry.ensure_schema(conn)
        for competencia, rows in dataset:
            path = _write_csv(
                settings.raw_dir
                / competencia[:4]
                / competencia[4:]
                / f"ArquivoTC{competencia}.csv",
                rows,
            )
            url = f"https://exemplo.invalid/ArquivoTC{competencia}.csv"
            file_id = registry.upsert_file(conn, url=url, competencia=competencia)
            registry.mark_file_collected(
                conn,
                file_id,
                status="downloaded",
                path=path.relative_to(settings.data_dir).as_posix(),
                sha256=sha256_file(path),
                size_bytes=path.stat().st_size,
            )
        relatorio = build(
            [competencia for competencia, _ in dataset],
            settings=settings,
            conn=conn,
            use_lock=False,
        )
        assert [resultado.status for resultado in relatorio.results] == [
            "published" for _ in dataset
        ]
    finally:
        conn.close()


def chaves_json(obj) -> set[str]:
    """Todas as chaves (em minúsculas) de um JSON, recursivamente."""
    encontradas: set[str] = set()
    if isinstance(obj, dict):
        for chave, valor in obj.items():
            encontradas.add(str(chave).lower())
            encontradas |= chaves_json(valor)
    elif isinstance(obj, list):
        for valor in obj:
            encontradas |= chaves_json(valor)
    return encontradas
