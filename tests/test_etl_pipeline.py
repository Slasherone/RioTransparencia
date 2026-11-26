"""Testes do ETL com dados sintéticos (sem rede, sem dados reais).

Cada teste é numerado no docstring (T01, T02, …) para rastrear os critérios de
aceite. Nenhum CSV sintético contém dado pessoal real.

Cobertura: parsing estrito (matrícula texto/zero à esquerda, linha em branco,
aspas soltas, campo extra, valor inválido, nulo), flags de duplicidade e
multiplicidade de chave, idempotência, publicação atômica, views DuckDB e CLI.
"""

from __future__ import annotations

import json
import sqlite3
from decimal import Decimal
from pathlib import Path

import polars as pl
import pytest

from riotransparencia.core.config import Settings
from riotransparencia.etl import store
from riotransparencia.etl.__main__ import main as cli_main
from riotransparencia.etl.build import FACT_COLUMNS
from riotransparencia.etl.canonical import decode_source, sha256_file
from riotransparencia.etl.publish import pointer_path, read_pointer
from riotransparencia.etl.run import build
from riotransparencia.etl.versions import CANONICAL_COLUMNS, FOLHA_MENSAL
from riotransparencia.etl.views import open_session, reset_sessions
from riotransparencia.ingest import registry

HEADER = ";".join(CANONICAL_COLUMNS)


def row(
    *,
    nome: str = "SERVIDOR SINTETICO",
    matricula: str = "00012345",
    ua: str = "UA/SINTETICA",
    tipo: str = "NORMAL",
    bruto: str = "1000,00",
    prev: str = "10,00",
    ir: str = "5,00",
    outros: str = "0,00",
    teto: str = "0,00",
    liquido: str = "985,00",
) -> tuple[str, ...]:
    return (nome, matricula, ua, tipo, bruto, prev, ir, outros, teto, liquido)


def write_csv(
    path: Path,
    rows: list[tuple[str, ...] | str],
    *,
    encoding: str = "cp1252",
    blank_every: int | None = None,
) -> Path:
    """Escreve CSV sintético no formato da fonte (``;``, CRLF, sem quoting)."""
    lines = [HEADER]
    for index, item in enumerate(rows, start=1):
        lines.append(item if isinstance(item, str) else ";".join(item))
        if blank_every and index % blank_every == 0:
            lines.append("")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode(encoding))
    return path


def new_settings(tmp_path: Path) -> Settings:
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    return settings


def register(conn: sqlite3.Connection, settings: Settings, competencia: str, path: Path) -> None:
    """Registra o arquivo sintético na tabela ``files`` (como o ingest faria)."""
    registry.ensure_schema(conn)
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


def prepare(
    tmp_path: Path,
    rows: list[tuple[str, ...] | str],
    *,
    competencia: str = "209901",
    encoding: str = "cp1252",
    blank_every: int | None = None,
) -> tuple[Settings, sqlite3.Connection, Path]:
    settings = new_settings(tmp_path)
    path = write_csv(
        settings.raw_dir / competencia[:4] / competencia[4:] / f"ArquivoTC{competencia}.csv",
        rows,
        encoding=encoding,
        blank_every=blank_every,
    )
    conn = sqlite3.connect(tmp_path / "operacional.sqlite3")
    conn.row_factory = sqlite3.Row
    register(conn, settings, competencia, path)
    return settings, conn, path


def run_build(settings: Settings, conn: sqlite3.Connection, competencia: str):
    return build([competencia], settings=settings, conn=conn, use_lock=False)


@pytest.fixture(autouse=True)
def _close_sessions():
    yield
    reset_sessions()


# --------------------------------------------------------------------------- #
# T01 — zero à esquerda preservado                                          #
# --------------------------------------------------------------------------- #

def test_t01_matricula_com_zero_a_esquerda_preservada(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="00012345")])
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901" / f"run={report.results[0].etl_run_id}"
            / "data.parquet"
        )
        assert fact["matricula"].to_list() == ["00012345"]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T02 — matrícula malformada vira flag e a competência publica              #
# --------------------------------------------------------------------------- #

def test_t02_matricula_malformada_flag_e_publica(tmp_path: Path) -> None:
    settings, conn, path = prepare(tmp_path, [row(matricula="12345-6")])
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        staging_path = (
            settings.staging_dir / "competencia=209901"
            / f"sha={sha256_file(path)[0:8]}" / "registros.parquet"
        )
        staging = pl.read_parquet(staging_path)
        assert staging["matricula"].to_list() == ["12345-6"]
        assert staging["matricula_formato_invalido"].to_list() == [True]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T03 — linha em branco ignorada                                            #
# --------------------------------------------------------------------------- #

def test_t03_linha_em_branco_ignorada(tmp_path: Path) -> None:
    rows = [row(matricula="1"), row(matricula="2"), row(matricula="3")]
    settings, conn, path = prepare(tmp_path, rows, blank_every=2)
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        assert report.results[0].rows == 3
        meta = json.loads(
            (
                settings.staging_dir / "competencia=209901"
                / f"sha={sha256_file(path)[0:8]}" / "meta.json"
            ).read_text(encoding="utf-8")
        )
        assert meta["blank_lines"] == 1
        assert meta["physical_lines"] == 5  # cabeçalho + 3 dados + 1 branco
        staging = pl.read_parquet(
            settings.staging_dir / "competencia=209901"
            / f"sha={sha256_file(path)[0:8]}" / "registros.parquet"
        )
        # source_line é a linha física: o branco depois do 2º dado desloca o 3º
        assert staging["source_line"].to_list() == [2, 3, 5]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T04 — aspas soltas não engolem linhas                                     #
# --------------------------------------------------------------------------- #

def test_t04_aspas_soltas_nao_engolem_linhas(tmp_path: Path) -> None:
    rows = [
        row(nome='SERVIDOR "APELIDO" X', matricula="1"),
        row(matricula="2"),
        row(matricula="3"),
    ]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        assert report.results[0].rows == 3
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901"
            / f"run={report.results[0].etl_run_id}" / "data.parquet"
        )
        assert fact.height == 3
        assert int(fact["aspa_literal"].sum()) == 1
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T05 — linha com campo extra falha a competência (fail-closed)             #
# --------------------------------------------------------------------------- #

def test_t05_campo_extra_falha_competencia(tmp_path: Path) -> None:
    settings, conn, _ = prepare(
        tmp_path, [row(matricula="1"), (*row(matricula="2"), "EXCEDENTE")]
    )
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "failed"
        assert "campos" in (report.results[0].motivo or "")
        assert not pointer_path(settings).exists()
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T06 — valor monetário inválido falha a competência                        #
# --------------------------------------------------------------------------- #

def test_t06_valor_monetario_invalido_falha(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(bruto="1.234,56")])
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "failed"
        assert "monet" in (report.results[0].motivo or "").lower()
        assert not pointer_path(settings).exists()
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T07 — chave de negócio duplicada conta registros_na_chave                 #
# --------------------------------------------------------------------------- #

def test_t07_chave_duplicada_conta_registros_na_chave(tmp_path: Path) -> None:
    rows = [
        row(matricula="0001", bruto="100,00"),
        row(matricula="0001", bruto="200,00"),
        row(matricula="0001", bruto="300,00"),
        row(matricula="0002"),
    ]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901"
            / f"run={report.results[0].etl_run_id}" / "data.parquet"
        )
        counts = dict(
            zip(fact["matricula"].to_list(), fact["registros_na_chave"].to_list(),
                strict=True)
        )
        assert counts == {"0001": 3, "0002": 1}
        assert report.results[0].keys_multiple == 1
        assert int(fact["multiplos_registros"].sum()) == 3
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T08 — duplicidade exata preservada e marcada                              #
# --------------------------------------------------------------------------- #

def test_t08_duplicidade_exata_preservada(tmp_path: Path) -> None:
    duplicate = row(matricula="0001", bruto="100,00")
    rows = [duplicate, duplicate, row(matricula="0002")]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901"
            / f"run={report.results[0].etl_run_id}" / "data.parquet"
        )
        assert fact.height == 3  # nenhuma linha removida
        group = fact["dup_exata_grupo"].to_list()
        assert group[0] is not None and group[0] == group[1]
        assert group[2] is None
        assert fact["dup_primario"].to_list() == [True, False, None]
        assert report.results[0].duplicate_groups == 1
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T09 — idempotência: segunda execução é unchanged                          #
# --------------------------------------------------------------------------- #

def test_t09_idempotencia_segunda_execucao_unchanged(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        first = run_build(settings, conn, "209901")
        assert first.results[0].status == "published"
        pointer_before = pointer_path(settings).read_bytes()
        run_dirs_before = sorted((settings.fact_dir / "competencia=209901").iterdir())

        second = run_build(settings, conn, "209901")
        assert second.results[0].status == "unchanged"
        assert pointer_path(settings).read_bytes() == pointer_before
        assert sorted((settings.fact_dir / "competencia=209901").iterdir()) == run_dirs_before
        assert second.results[0].etl_run_id == first.results[0].etl_run_id
        rows = conn.execute(
            "SELECT status, count(*) FROM etl_competencia GROUP BY status"
        ).fetchall()
        assert {r[0]: r[1] for r in rows} == {"published": 1, "unchanged": 1}
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T10 — publicação atômica: falha não move o ponteiro                       #
# --------------------------------------------------------------------------- #

def test_t10_falha_no_meio_nao_move_ponteiro(tmp_path: Path) -> None:
    settings, conn, path = prepare(tmp_path, [row(matricula="1")])
    try:
        first = run_build(settings, conn, "209901")
        assert first.results[0].status == "published"
        pointer_before = pointer_path(settings).read_bytes()

        # mesmos bytes? não: arquivo novo, com valor inválido, registrado de novo
        write_csv(path, [row(matricula="1", bruto="10,999")])
        file_row = conn.execute(
            "SELECT id FROM files WHERE competencia = '209901'"
        ).fetchone()
        registry.mark_file_collected(
            conn,
            int(file_row["id"]),
            status="downloaded",
            path=path.relative_to(settings.data_dir).as_posix(),
            sha256=sha256_file(path),
            size_bytes=path.stat().st_size,
        )
        second = run_build(settings, conn, "209901")
        assert second.results[0].status == "failed"
        assert pointer_path(settings).read_bytes() == pointer_before
        pointer = read_pointer(settings)
        assert pointer["209901"]["etl_run_id"] == first.results[0].etl_run_id
        row_db = conn.execute(
            "SELECT status, motivo_falha FROM etl_competencia WHERE run_id = ?",
            (second.run_id,),
        ).fetchone()
        assert row_db["status"] == "failed" and row_db["motivo_falha"]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T11 — SHA do arquivo divergente do SQLite falha                           #
# --------------------------------------------------------------------------- #

def test_t11_sha_divergente_falha(tmp_path: Path) -> None:
    settings, conn, path = prepare(tmp_path, [row(matricula="1")])
    try:
        path.write_bytes(path.read_bytes().replace(b"SERVIDOR", b"SERVID0R"))
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "failed"
        assert "SHA-256" in (report.results[0].motivo or "")
        assert not pointer_path(settings).exists()
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T12 — campo obrigatório vazio falha                                        #
# --------------------------------------------------------------------------- #

def test_t12_campo_vazio_falha(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(nome="")])
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "failed"
        assert "vazio" in (report.results[0].motivo or "")
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T13 — schema divergente falha antes de ler dados                           #
# --------------------------------------------------------------------------- #

def test_t13_schema_divergente_falha(tmp_path: Path) -> None:
    settings, conn, path = prepare(tmp_path, [row()])
    try:
        bad_header = HEADER.replace("TIPO_FOLHA", "TIPO")
        path.write_bytes(("\r\n".join([bad_header, ";".join(row())]) + "\r\n").encode("cp1252"))
        registry.mark_file_collected(
            conn,
            int(conn.execute("SELECT id FROM files").fetchone()["id"]),
            status="downloaded",
            path=path.relative_to(settings.data_dir).as_posix(),
            sha256=sha256_file(path),
            size_bytes=path.stat().st_size,
        )
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "failed"
        assert "schema" in (report.results[0].motivo or "")
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T14 — totais preservados e relatório de qualidade agregado                #
# --------------------------------------------------------------------------- #

def test_t14_totais_preservados_no_relatorio(tmp_path: Path) -> None:
    rows = [
        row(matricula="1", tipo="NORMAL", bruto="1000,00", liquido="950,00"),
        row(matricula="2", tipo="NORMAL", bruto="2000,50", liquido="1900,50"),
        row(matricula="3", tipo="PREVNORMAL", bruto="300,00", liquido="300,00"),
    ]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        report = run_build(settings, conn, "209901")
        run_id = report.results[0].etl_run_id
        run_path = settings.fact_dir / "competencia=209901" / f"run={run_id}"
        quality = json.loads((run_path / "quality.json").read_text(encoding="utf-8"))
        totals = quality["totais"]["fato"]
        assert Decimal(totals["valor_bruto"]) == Decimal("3300.50")
        assert Decimal(totals["valor_liquido"]) == Decimal("3150.50")
        by_type = {
            item["tipo_folha"]: item for item in quality["tipo_folha"][
                "registros_e_soma_bruta_por_tipo"
            ]
        }
        assert Decimal(by_type["NORMAL"]["soma_bruto"]) == Decimal("3000.50")
        assert by_type["PREVNORMAL"]["registros"] == 1
        # relatório não guarda valor individual nem matrícula
        assert "matricula" not in json.dumps(quality["tipo_folha"])
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T15 — decoding sem perda: cp1252 e fallback latin-1                       #
# --------------------------------------------------------------------------- #

def test_t15_decoding_cp1252_e_latin1_sem_perda() -> None:
    text = "JOSÉ;1;UA;NORMAL;1,00;0,00;0,00;0,00;0,00;1,00\r\n"
    decoded, encoding, method = decode_source(text.encode("cp1252"))
    assert encoding == "cp1252" and method == "strict-decode"
    assert decoded == text
    # 0x81 é indefinido em cp1252 → latin-1 sem substituição
    broken = text.encode("cp1252").replace("JOSÉ".encode("cp1252"), b"J\x81S\xc9", 1)
    decoded, encoding, method = decode_source(broken)
    assert encoding == "latin-1" and method == "fallback"
    assert "J\x81S\xc9" in decoded


# --------------------------------------------------------------------------- #
# T16 — view de desvio não altera valores                                    #
# --------------------------------------------------------------------------- #

def test_t16_view_desvio_nao_altera_valores(tmp_path: Path) -> None:
    settings, conn, _ = prepare(
        tmp_path,
        [row(matricula="1", bruto="100,00", prev="10,00", ir="5,00",
             outros="0,00", teto="0,00", liquido="95,00")],
    )
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        session = open_session(settings)
        result = session.query(
            "SELECT valor_bruto, valor_liquido, desvio_liquido, liquido_confere "
            "FROM v_desvio_liquido"
        )
        bruto, liquido, desvio, confere = result[0]
        assert bruto == Decimal("100.00")
        assert liquido == Decimal("95.00")
        assert desvio == Decimal("-10.00")
        assert confere is False
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T17 — v_pagamento ignora run não publicado                                #
# --------------------------------------------------------------------------- #

def test_t17_view_ignora_run_nao_publicado(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        report = run_build(settings, conn, "209901")
        run_id = report.results[0].etl_run_id
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901" / f"run={run_id}" / "data.parquet"
        )
        fake = fact.with_columns(pl.lit("naopublicado0000").alias("etl_run_id"))
        fake_dir = settings.fact_dir / "competencia=209901" / "run=naopublicado0000"
        fake_dir.mkdir(parents=True)
        fake.write_parquet(fake_dir / "data.parquet")

        session = open_session(settings)
        total = session.query("SELECT count(*) FROM v_pagamento")[0][0]
        runs = session.query("SELECT DISTINCT etl_run_id FROM v_pagamento")
        assert total == 1
        assert runs == [(run_id,)]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T18 — conjuntos de folha: folha_mensal e complementos                     #
# --------------------------------------------------------------------------- #

def test_t18_conjuntos_folha_mensal_e_complementos(tmp_path: Path) -> None:
    rows = [
        row(matricula="1", tipo="NORMAL"),
        row(matricula="2", tipo="NORMAL"),
        row(matricula="3", tipo="PREVNORMAL"),
        row(matricula="4", tipo="SUPLEMENTO 18"),
    ]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        run_build(settings, conn, "209901")
        session = open_session(settings)
        by_set = dict(
            session.query(
                "SELECT conjunto_id, count(*) FROM v_folha_conjunto GROUP BY conjunto_id"
            )
        )
        assert by_set == {FOLHA_MENSAL["id"]: 2, "complementos": 2}
        assert session.query("SELECT count(*) FROM v_pagamento")[0][0] == 4
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T19 — v_chave_registro agrega a chave de negócio                          #
# --------------------------------------------------------------------------- #

def test_t19_view_chave_registro(tmp_path: Path) -> None:
    rows = [
        row(matricula="0001", bruto="100,00"),
        row(matricula="0001", bruto="200,00"),
        row(matricula="0002"),
    ]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        run_build(settings, conn, "209901")
        session = open_session(settings)
        result = session.query(
            "SELECT matricula, registros, soma_bruto, registros_na_chave "
            "FROM v_chave_registro ORDER BY matricula"
        )
        assert result[0] == ("0001", 2, Decimal("300.00"), 2)
        assert result[1] == ("0002", 1, Decimal("1000.00"), 1)
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T20 — CLI: códigos de saída e status                                      #
# --------------------------------------------------------------------------- #

def test_t20_cli_build_e_status(tmp_path: Path, monkeypatch, capsys) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        import sqlite3 as sqlite

        import riotransparencia.db.bootstrap as db_bootstrap
        import riotransparencia.etl.__main__ as cli
        import riotransparencia.etl.run as run_mod
        from riotransparencia.core.config import get_settings

        def conn_factory():
            connection = sqlite.connect(tmp_path / "operacional.sqlite3")
            connection.row_factory = sqlite.Row
            return connection

        # Guarda dupla: env + funções patcheadas. Nenhum caminho do CLI pode
        # cair na base real por engano.
        monkeypatch.setenv("RIO_DATA_DIR", str(settings.data_dir))
        get_settings.cache_clear()
        monkeypatch.setattr(cli, "get_settings", lambda: settings)
        monkeypatch.setattr(cli, "get_conn", conn_factory)
        monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
        monkeypatch.setattr(db_bootstrap, "get_conn", conn_factory)

        assert cli_main(["build", "--competencias", "209901"]) == 0
        captured = capsys.readouterr().out
        assert "published" in captured
        # nenhuma matrícula/valor de linha no stdout
        assert "00012345" not in captured
        assert cli_main(["status"]) == 0
        status_out = capsys.readouterr().out
        assert "209901" in status_out
        assert "publicada" in status_out
    finally:
        from riotransparencia.core.config import get_settings

        get_settings.cache_clear()
        conn.close()


def test_t21_cli_build_com_falha_retorna_1(tmp_path: Path, monkeypatch, capsys) -> None:
    settings, conn, _ = prepare(tmp_path, [row(bruto="invalido")])
    try:
        import sqlite3 as sqlite

        import riotransparencia.db.bootstrap as db_bootstrap
        import riotransparencia.etl.__main__ as cli
        import riotransparencia.etl.run as run_mod
        from riotransparencia.core.config import get_settings

        def conn_factory():
            connection = sqlite.connect(tmp_path / "operacional.sqlite3")
            connection.row_factory = sqlite.Row
            return connection

        monkeypatch.setenv("RIO_DATA_DIR", str(settings.data_dir))
        get_settings.cache_clear()
        monkeypatch.setattr(cli, "get_settings", lambda: settings)
        monkeypatch.setattr(cli, "get_conn", conn_factory)
        monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
        monkeypatch.setattr(db_bootstrap, "get_conn", conn_factory)

        assert cli_main(["build", "--competencias", "209901"]) == 1
        assert "falha" in capsys.readouterr().out.lower()
    finally:
        from riotransparencia.core.config import get_settings

        get_settings.cache_clear()
        conn.close()


# --------------------------------------------------------------------------- #
# T22 — run-id duplicado é rejeitado                                        #
# --------------------------------------------------------------------------- #

def test_t22_run_id_duplicado_rejeitado(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        first = build(
            ["209901"], "RUN-FIXO", settings=settings, conn=conn, use_lock=False
        )
        assert first.status == "ok"
        with pytest.raises(Exception) as excinfo:
            build(["209901"], "RUN-FIXO", settings=settings, conn=conn, use_lock=False)
        assert "já usado" in str(excinfo.value)
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T23 — schema do fato e staging conferem com o canônico                    #
# --------------------------------------------------------------------------- #

def test_t23_schema_do_fato_canonico(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        report = run_build(settings, conn, "209901")
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901"
            / f"run={report.results[0].etl_run_id}" / "data.parquet"
        )
        assert tuple(fact.columns) == FACT_COLUMNS
        assert fact["valor_bruto"].dtype == pl.Decimal(precision=14, scale=2)
        assert fact["matricula"].dtype == pl.String
        assert fact["competencia"].dtype == pl.Int32
        assert fact["source_line"].dtype == pl.Int32
        metadata = pl.read_parquet_metadata(
            settings.fact_dir / "competencia=209901"
            / f"run={report.results[0].etl_run_id}" / "data.parquet"
        )
        assert metadata["etl_version"] == "1.0.0"
        assert metadata["arquivo_sha256"] == sha256_file(
            settings.raw_dir / "2099" / "01" / "ArquivoTC209901.csv"
        )
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T25 — líquido negativo é exceção medida: preservado, contado e publicado  #
# --------------------------------------------------------------------------- #

def test_t25_liquido_negativo_preservado_e_contado(tmp_path: Path) -> None:
    rows = [
        row(matricula="1", bruto="100,00", prev="10,00", ir="0,00",
            outros="0,00", teto="0,00", liquido="-50,00"),
        row(matricula="2"),
    ]
    settings, conn, _ = prepare(tmp_path, rows)
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "published"
        run_id = report.results[0].etl_run_id
        fact = pl.read_parquet(
            settings.fact_dir / "competencia=209901" / f"run={run_id}" / "data.parquet"
        )
        assert fact["valor_liquido"].to_list()[0] == Decimal("-50.00")
        quality = json.loads(
            (
                settings.fact_dir / "competencia=209901" / f"run={run_id}" / "quality.json"
            ).read_text(encoding="utf-8")
        )
        assert quality["identidade_contabil"]["liquido_negativo"] == 1
        session = open_session(settings)
        assert session.query(
            "SELECT count(*) FROM v_pagamento WHERE valor_liquido < 0"
        )[0][0] == 1
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T26 — negativo em coluna que não é líquido continua falhando              #
# --------------------------------------------------------------------------- #

def test_t26_negativo_em_bruto_falha(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(bruto="-100,00")])
    try:
        report = run_build(settings, conn, "209901")
        assert report.results[0].status == "failed"
        assert "monet" in (report.results[0].motivo or "").lower()
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T27 — falha no SQLite depois do ponteiro restaura o ponteiro anterior     #
# --------------------------------------------------------------------------- #

def test_t27_falha_sqlite_restaura_ponteiro(tmp_path: Path, monkeypatch) -> None:
    settings, conn, path = prepare(tmp_path, [row(matricula="1")])
    try:
        first = run_build(settings, conn, "209901")
        assert first.results[0].status == "published"
        pointer_before = pointer_path(settings).read_bytes()

        # novo conteúdo (SHA novo) força um build novo
        write_csv(path, [row(matricula="1"), row(matricula="2")])
        file_row = conn.execute(
            "SELECT id FROM files WHERE competencia = '209901'"
        ).fetchone()
        registry.mark_file_collected(
            conn,
            int(file_row["id"]),
            status="downloaded",
            path=path.relative_to(settings.data_dir).as_posix(),
            sha256=sha256_file(path),
            size_bytes=path.stat().st_size,
        )

        original = store.record_competencia

        def failing_record(conn_arg, **kwargs):
            if kwargs.get("status") == "published":
                raise RuntimeError("falha simulada no SQLite")
            return original(conn_arg, **kwargs)

        monkeypatch.setattr(store, "record_competencia", failing_record)
        second = run_build(settings, conn, "209901")
        assert second.results[0].status == "failed"
        assert "PublishError" in (second.results[0].motivo or "")
        assert pointer_path(settings).read_bytes() == pointer_before
        assert read_pointer(settings)["209901"]["etl_run_id"] == first.results[0].etl_run_id
        # o run novo não ficou publicado, mas o run anterior segue íntegro
        session = open_session(settings)
        assert session.query("SELECT count(*) FROM v_pagamento")[0][0] == 1
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T28 — retentativa depois de falha entre manifesto e ponteiro              #
# --------------------------------------------------------------------------- #

def test_t28_retentativa_de_publicacao_interrompida(tmp_path: Path, monkeypatch) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        import riotransparencia.etl.publish as publish_mod

        def broken_pointer(*args, **kwargs):
            raise OSError("falha simulada ao gravar o ponteiro")

        monkeypatch.setattr(publish_mod, "_write_pointer", broken_pointer)
        first = run_build(settings, conn, "209901")
        assert first.results[0].status == "failed"
        assert not pointer_path(settings).exists()

        monkeypatch.undo()
        second = run_build(settings, conn, "209901")
        assert second.results[0].status == "published"
        assert read_pointer(settings)["209901"]["rows"] == 1
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# T24 — estado operacional registrado em etl_runs/etl_competencia           #
# --------------------------------------------------------------------------- #

def test_t24_estado_operacional(tmp_path: Path) -> None:
    settings, conn, _ = prepare(tmp_path, [row(matricula="1")])
    try:
        report = run_build(settings, conn, "209901")
        run_row = conn.execute(
            "SELECT status, competencias_ok, competencias_falhas, duration_ms "
            "FROM etl_runs WHERE run_id = ?",
            (report.run_id,),
        ).fetchone()
        assert run_row["status"] == "ok"
        assert run_row["competencias_ok"] == 1
        assert run_row["competencias_falhas"] == 0
        assert run_row["duration_ms"] is not None
        comp_row = conn.execute(
            "SELECT status, rows, fingerprint, parquet_path FROM etl_competencia "
            "WHERE run_id = ?",
            (report.run_id,),
        ).fetchone()
        assert comp_row["status"] == "published"
        assert comp_row["rows"] == 1
        assert len(comp_row["fingerprint"]) == 64
        assert Path(settings.data_dir / comp_row["parquet_path"]).exists()
        assert store.last_result_per_competencia(conn)["209901"]["status"] == "published"
    finally:
        conn.close()
