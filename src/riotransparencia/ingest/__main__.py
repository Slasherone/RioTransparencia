"""CLI da camada de ingestão.

Uso (com o venv ativado ou caminho completo do python):

    python -m riotransparencia.ingest catalog
    python -m riotransparencia.ingest update [--competencias 202111,202610] [--force]
    python -m riotransparencia.ingest inspect [--competencias 202111,202610] [--compare]

Configuração via variáveis de ambiente ``RIO_*`` (ex.: ``RIO_DATA_DIR``).
Logs em ``data/logs/app.log``.
"""

from __future__ import annotations

import argparse
import logging
import sys

from riotransparencia.core.config import get_settings
from riotransparencia.core.logging import setup_logging
from riotransparencia.ingest import catalog as catalog_mod
from riotransparencia.ingest import downloader, inspect_csv, registry

logger = logging.getLogger(__name__)


def _parse_competencias(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    items = [item.strip() for item in raw.split(",") if item.strip()]
    for item in items:
        if not catalog_mod.validate_competencia(item):
            raise SystemExit(f"Competência inválida: {item!r} (esperado AAAAMM)")
    return items


def cmd_catalog(args: argparse.Namespace) -> int:
    settings = get_settings()
    session = downloader.build_session()
    payload, dated_path, latest_path = catalog_mod.refresh_catalog(session, settings.metadata_dir, source_url=args.url)
    print(f"Catálogo: {catalog_mod.catalog_summary(payload)}")
    print(f"  salvo em: {dated_path}")
    print(f"  latest:   {latest_path}")
    for entry in catalog_mod.entries_from_payload(payload):
        print(f"  {entry.competencia}  {entry.display_name:<28} {entry.url}")
    return 0


def cmd_update(args: argparse.Namespace) -> int:
    settings = get_settings()
    competencias = _parse_competencias(args.competencias)

    conn = registry.connect()
    try:
        payload = catalog_mod.load_latest_catalog(settings.metadata_dir)
        if payload is None or args.refresh_catalog:
            logger.info("Catálogo local ausente/atualização pedida; buscando na fonte...")
            session = downloader.build_session()
            payload, _, _ = catalog_mod.refresh_catalog(session, settings.metadata_dir)
        entries = catalog_mod.entries_from_payload(payload)

        session = downloader.build_session()
        results = downloader.update_competencias(
            conn, entries, settings, session,
            competencias=competencias,
            max_size_bytes=args.max_size_bytes,
            attempts=args.attempts,
            force=args.force,
        )
    finally:
        conn.close()

    failures = 0
    for result in results:
        sha8 = (result.sha256 or "")[:8] or "-"
        size = f"{result.size_bytes:,}".replace(",", ".") if result.size_bytes else "-"
        print(
            f"  {result.competencia}  {result.status:<17} bytes={size:<12} sha256={sha8}.. "
            f"http={result.http_status}"
            + (f"  ERRO: {result.error}" if result.error else "")
        )
        if result.status in ("failed", "skipped_too_large"):
            failures += 1
    return 1 if failures else 0


def cmd_inspect(args: argparse.Namespace) -> int:
    settings = get_settings()
    competencias = _parse_competencias(args.competencias)

    conn = registry.connect()
    try:
        payloads = inspect_csv.inspect_from_registry(conn, settings, competencias=competencias)
    finally:
        conn.close()

    if not payloads:
        print("Nenhum arquivo inspecionado (nada baixado ou competências inexistentes).")
        return 1

    for payload in payloads:
        file_info = payload["file"]
        fmt = payload["format"]
        print(
            "  {comp}: {rows} linhas, {cols} colunas, encoding={enc} ({encm}), "
            "delim={delim!r}, eol={eol}, sha256={sha}..".format(
                comp=file_info["competencia"] or file_info["name"],
                rows=f"{payload['rows']:,}".replace(",", "."),
                cols=len(payload["columns"]),
                enc=fmt["encoding"],
                encm=fmt["encoding_method"],
                delim=fmt["delimiter"],
                eol=fmt["line_terminator"],
                sha=file_info["sha256"][:8],
            )
        )
        structure = payload["structure"]
        print(
            "    estrutura: {lines} linhas físicas, campos/linha={dist}, "
            "aspas duplas={quotes}, quoting={quoting}".format(
                lines=f"{structure['physical_lines']:,}".replace(",", "."),
                dist=structure["field_count_distribution"],
                quotes=structure["double_quote_chars"],
                quoting=fmt["quoting"],
            )
        )
        if not payload["integrity_ok"]:
            print(
                "    ATENÇÃO: integridade não confirmada "
                f"({payload['rows']} lidos de {payload['rows_expected']} esperados) — ver notes no JSON."
            )
        dups = payload["duplicates"]
        print(
            f"    duplicidades exatas: {dups['rows_involved']} linhas em {dups['groups']} grupos "
            f"({dups['redundant_rows']} redundantes)"
        )
        for column in payload["columns"]:
            print(
                f"    [{column['index']:>2}] {column['name']:<40} {column['inferred_type']!s:<8} "
                f"missing={column['missing_count']} ({(column['missing_rate'] or 0):.2%}) "
                f"unique={column['unique_count']}"
            )
        print(f"    salvo em: {settings.metadata_dir / ('inspection_' + str(file_info['competencia'] or file_info['name']) + '.json')}")

    if args.compare and len(payloads) >= 2:
        ordered = sorted(payloads, key=lambda p: str(p["file"]["competencia"]))
        comparison = inspect_csv.compare_inspections(ordered[0], ordered[-1])
        out_path = inspect_csv.save_comparison(comparison, settings.metadata_dir)
        print(
            f"  comparação {comparison['competencia_a']} vs {comparison['competencia_b']}: "
            f"só em A={comparison['columns_only_in_a']}, só em B={comparison['columns_only_in_b']}, "
            f"mudanças de tipo={len(comparison['dtype_changes'])}"
        )
        print(f"    salvo em: {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m riotransparencia.ingest",
        description="Ingestão dos CSVs oficiais da folha da Prefeitura do Rio.",
    )
    parser.add_argument("--log-level", default=None, help="DEBUG/INFO/WARNING/ERROR")
    sub = parser.add_subparsers(dest="command", required=True)

    p_catalog = sub.add_parser("catalog", help="busca e salva o catálogo de arquivos da fonte")
    p_catalog.add_argument("--url", default=catalog_mod.CATALOG_URL)
    p_catalog.set_defaults(func=cmd_catalog)

    p_update = sub.add_parser("update", help="download incremental (novos/alterados)")
    p_update.add_argument("--competencias", default=None, help="lista AAAAMM,AAAAMM (padrão: todas)")
    p_update.add_argument(
        "--max-size-bytes", type=int, default=downloader.DEFAULT_MAX_SIZE_BYTES,
        help="limite de segurança por arquivo (padrão: 1 GiB)",
    )
    p_update.add_argument("--force", action="store_true", help="re-baixa ignorando ETag/Last-Modified")
    p_update.add_argument(
        "--attempts", type=int, default=downloader.DEFAULT_ATTEMPTS,
        help=f"tentativas por arquivo com retomada via Range (padrão: {downloader.DEFAULT_ATTEMPTS})",
    )
    p_update.add_argument("--refresh-catalog", action="store_true", help="re-busca o catálogo na fonte antes")
    p_update.set_defaults(func=cmd_update)

    p_inspect = sub.add_parser("inspect", help="inspeção de schema/qualidade dos arquivos baixados")
    p_inspect.add_argument("--competencias", default=None, help="lista AAAAMM,AAAAMM (padrão: todas baixadas)")
    p_inspect.add_argument("--compare", action="store_true", help="gera comparação entre a 1ª e a última competência")
    p_inspect.set_defaults(func=cmd_inspect)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    setup_logging(args.log_level or settings.log_level, settings.logs_dir)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
