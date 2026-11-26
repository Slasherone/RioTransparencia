"""CLI do ETL.

Uso (com o venv do projeto):

    python -m riotransparencia.etl build [--competencias 202111,202610] [--run-id X]
    python -m riotransparencia.etl status [--competencias 202111,202610]

``build`` sem ``--competencias`` processa todas as competências registradas em
``files`` (com SHA-256). Códigos de saída: ``0`` quando nenhuma competência
falhou (publicada ou ``unchanged``), ``1`` quando houve falha. ``status`` lista o
que está publicado (ponteiro ``_meta``) e o último resultado por competência,
apenas com agregados.
"""

from __future__ import annotations

import argparse
import logging
import sys

from riotransparencia.core.config import get_settings
from riotransparencia.core.logging import setup_logging
from riotransparencia.db.bootstrap import get_conn
from riotransparencia.etl import store
from riotransparencia.etl.canonical import validate_competencia
from riotransparencia.etl.errors import EtlError, LockError
from riotransparencia.etl.publish import read_pointer
from riotransparencia.etl.run import build

logger = logging.getLogger(__name__)


def _parse_competencias(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    items = [item.strip() for item in raw.split(",") if item.strip()]
    for item in items:
        try:
            validate_competencia(item)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc
    return items


def _fmt_int(value: int | None) -> str:
    if value is None:
        return "-"
    return f"{value:,}".replace(",", ".")


def cmd_build(args: argparse.Namespace) -> int:
    competencias = _parse_competencias(args.competencias)
    try:
        report = build(
            competencias,
            args.run_id,
            force_unlock=args.force_unlock,
        )
    except LockError as exc:
        print(f"Build não iniciado: {exc}")
        return 1

    print(
        f"run={report.run_id} status={report.status} "
        f"duração={report.duration_ms / 1000:.1f}s "
        f"publicadas={report.published} inalteradas={report.unchanged} falhas={report.failed}"
    )
    for result in report.results:
        sha = (result.fingerprint or "")[:8] or "-"
        extras = []
        if result.duplicate_groups is not None:
            extras.append(f"dup_grupos={result.duplicate_groups}")
        if result.keys_multiple is not None:
            extras.append(f"chaves_multiplas={result.keys_multiple}")
        if result.etl_run_id:
            extras.append(f"run={result.etl_run_id}")
        suffix = ("  " + " ".join(extras)) if extras else ""
        motivo = f"  motivo: {result.motivo}" if result.motivo else ""
        print(
            f"  {result.competencia}  {result.status:<9} "
            f"linhas={_fmt_int(result.rows):>10} {result.duration_ms:>6}ms "
            f"fingerprint={sha}{suffix}{motivo}"
        )
        for warning in result.avisos:
            print(f"      aviso: {warning}")
    if report.failed:
        print(f"ATENÇÃO: {report.failed} competência(s) falharam e não foram publicadas.")
    return 0 if report.failed == 0 else 1


def cmd_status(args: argparse.Namespace) -> int:
    settings = get_settings()
    settings.ensure_dirs()
    competencias = _parse_competencias(args.competencias)
    conn = get_conn()
    try:
        store.ensure_schema(conn)
        registered = {
            str(row[0])
            for row in conn.execute(
                "SELECT DISTINCT competencia FROM files WHERE sha256 IS NOT NULL"
            ).fetchall()
        }
        last = store.last_result_per_competencia(conn)
        last_run = conn.execute(
            "SELECT * FROM etl_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()

    pointer = read_pointer(settings)
    selected = sorted(
        set(competencias) if competencias else (registered | set(pointer) | set(last))
    )
    if not selected:
        print("Nenhuma competência registrada ou publicada.")
        return 0

    print(
        f"{'competencia':<11} {'publicado':<9} {'linhas':>10} {'run':<17} "
        f"{'último_run':<11} {'status':<10} {'motivo'}"
    )
    published = 0
    published_rows = 0
    for competencia in selected:
        entry = pointer.get(competencia)
        result = last.get(competencia)
        if entry:
            published += 1
            published_rows += int(entry["rows"])
            print(
                f"{competencia:<11} {'sim':<9} {_fmt_int(int(entry['rows'])):>10} "
                f"{entry['etl_run_id']:<17} "
                f"{(result['run_id'] if result else '-'):<11} "
                f"{(result['status'] if result else '-'):<10} "
                f"{(result['motivo_falha'] if result and result['motivo_falha'] else '')}"
            )
        else:
            print(
                f"{competencia:<11} {'não':<9} {'-':>10} {'-':<17} "
                f"{(result['run_id'] if result else '-'):<11} "
                f"{(result['status'] if result else '-'):<10} "
                f"{(result['motivo_falha'] if result and result['motivo_falha'] else '')}"
            )

    print(
        f"\nResumo: {len(selected)} competência(s) — {published} publicada(s) "
        f"({_fmt_int(published_rows)} registros), "
        f"{len(selected) - published} não publicada(s)."
    )
    if last_run is not None:
        print(
            f"Último run: {last_run['run_id']} status={last_run['status']} "
            f"etl={last_run['etl_version']} "
            f"ok={last_run['competencias_ok']} "
            f"inalteradas={last_run['competencias_unchanged']} "
            f"falhas={last_run['competencias_falhas']} "
            f"duração={(last_run['duration_ms'] or 0) / 1000:.1f}s"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m riotransparencia.etl",
        description="ETL da folha: staging, Parquet, views e publicação.",
    )
    parser.add_argument("--log-level", default=None, help="DEBUG/INFO/WARNING/ERROR")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="processa competências e publica o fato Parquet")
    p_build.add_argument(
        "--competencias", default=None,
        help="lista AAAAMM,AAAAMM (padrão: todas as registradas em files)",
    )
    p_build.add_argument(
        "--run-id", default=None,
        help="identificador da invocação (o id do build continua sendo o do conteúdo)",
    )
    p_build.add_argument(
        "--force-unlock", action="store_true",
        help="sobrescreve data/metadata/etl.lock (use só com certeza de que não há ETL ativo)",
    )
    p_build.set_defaults(func=cmd_build)

    p_status = sub.add_parser("status", help="mostra o que está publicado por competência")
    p_status.add_argument("--competencias", default=None, help="lista AAAAMM,AAAAMM (padrão: todas)")
    p_status.set_defaults(func=cmd_status)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    setup_logging(args.log_level or settings.log_level, settings.logs_dir)
    try:
        return args.func(args)
    except EtlError as exc:
        print(f"Erro: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
