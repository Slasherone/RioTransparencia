"""CLI da camada de ingestão.

Uso (com o venv ativado ou caminho completo do python):

    python -m riotransparencia.ingest catalog
    python -m riotransparencia.ingest update [--competencias 202111,202610] [--force] [--concurrency 4]
    python -m riotransparencia.ingest backfill --from 202101 --to 202110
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


def _competencia_arg(value: str) -> str:
    if not catalog_mod.validate_competencia(value):
        raise argparse.ArgumentTypeError(f"competência inválida: {value!r} (esperado AAAAMM)")
    return value


def _concurrency_arg(value: str) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("concurrency deve ser inteiro") from exc
    if not 1 <= number <= downloader.MAX_CONCURRENCY:
        raise argparse.ArgumentTypeError(
            f"concurrency deve estar entre 1 e {downloader.MAX_CONCURRENCY}"
        )
    return number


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
        official_count = len(entries)

        extra_used = 0
        extra_payload = catalog_mod.load_extra_catalog(settings.metadata_dir)
        if extra_payload:
            entries, added = catalog_mod.merge_entries(
                entries, catalog_mod.entries_from_extra_payload(extra_payload)
            )
            extra_used = len(added)
            if added:
                logger.info(
                    "Backfill: %d competências de %s usadas (fora do catálogo oficial).",
                    extra_used, catalog_mod.CATALOG_EXTRA_FILENAME,
                )

        session = downloader.build_session()
        results = downloader.update_competencias(
            conn, entries, settings, session,
            competencias=competencias,
            max_size_bytes=args.max_size_bytes,
            attempts=args.attempts,
            force=args.force,
            concurrency=args.concurrency,
        )
    finally:
        conn.close()

    print(
        f"Catálogo: {len(entries)} competências "
        f"({official_count} oficiais + {extra_used} de backfill); "
        f"concorrência={args.concurrency}"
    )
    failures = 0
    for result in results:
        sha8 = (result.sha256 or "")[:8] or "-"
        size = f"{result.size_bytes:,}".replace(",", ".") if result.size_bytes else "-"
        extra = f" modo={result.transfer_mode}" if result.transfer_mode else ""
        if result.note:
            extra += f" ({result.note})"
        if result.attempts:
            extra += f" tentativas={result.attempts}"
        if result.partial_bytes:
            extra += f" parcial={result.partial_bytes}"
        print(
            f"  {result.competencia}  {result.status:<17} bytes={size:<12} sha256={sha8}.. "
            f"http={result.http_status}{extra}"
            + (f"  ERRO: {result.error}" if result.error else "")
        )
        if result.status in ("failed", "skipped_too_large"):
            failures += 1
    return 1 if failures else 0


def cmd_backfill(args: argparse.Namespace) -> int:
    """Sonda URLs diretas fora da janela publicada (somente HEAD; nada é baixado)."""
    settings = get_settings()
    session = downloader.build_session()
    try:
        payload, path = catalog_mod.run_backfill(
            session, settings.metadata_dir, args.from_comp, args.to_comp,
        )
    except ValueError as exc:
        print(f"Backfill abortado: {exc}")
        return 2

    print(
        f"Sondagem direta {payload['probe_from']}..{payload['probe_to']} "
        f"(somente HEAD; nenhum CSV baixado)"
    )
    print(
        f"  presentes: {payload['present_count']} | "
        f"preservados (probe inconclusivo): {payload.get('preserved_count', 0)} | "
        f"ausentes (404): {payload['absent_count']} | "
        f"inconclusivos: {payload['inconclusive_count']}"
    )
    for item in payload["entries"]:
        print(
            f"    presente  {item['competencia']}  "
            f"{item['content_length']} bytes  http={item['http_status']}"
        )
    for item in payload["absent"]:
        print(f"    ausente   {item['competencia']}  http={item['http_status']}")
    for item in payload["inconclusive"]:
        print(
            f"    INCONCL.  {item['competencia']}  http={item['http_status']}  {item['error']}"
        )
    print(f"  salvo em: {path}")
    return 1 if payload["inconclusive_count"] else 0


def cmd_inspect(args: argparse.Namespace) -> int:
    """Inspeciona os arquivos e retorna 1 se qualquer um reprovar.

    O retorno agregado fica aqui (``integrity_ok`` falso, inspeção que falhou ou
    hash de disco diferente do registrado). ``inspect_from_registry`` já captura
    ``InspectError`` por arquivo e continua os demais, devolvendo um payload com
    ``inspection_failed=True``; este comando o contabiliza como falha.
    """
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

    failures: list[str] = []
    for payload in payloads:
        file_info = payload.get("file", {})
        rotulo = str(file_info.get("competencia") or file_info.get("name") or "?")
        if payload.get("inspection_failed"):
            nota = (payload.get("notes") or ["falha de inspeção"])[-1]
            print(f"  {rotulo}: INSPEÇÃO FALHOU — {nota}")
            failures.append(rotulo)
            continue

        fmt = payload["format"]
        integrity_ok = payload.get("integrity_ok") is True
        registry_sha = file_info.get("registry_sha256")
        sha_mismatch = bool(registry_sha and registry_sha != file_info.get("sha256"))
        if not integrity_ok or sha_mismatch:
            failures.append(rotulo)

        print(
            "  {comp}: {rows} linhas, {cols} colunas, encoding={enc} ({encm}), "
            "delim={delim!r}, eol={eol}, sha256={sha}..".format(
                comp=rotulo,
                rows=f"{payload['rows']:,}".replace(",", "."),
                cols=len(payload["columns"]),
                enc=fmt["encoding"],
                encm=fmt["encoding_method"],
                delim=fmt["delimiter"],
                eol=fmt["line_terminator"],
                sha=(file_info.get("sha256") or "")[:8],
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
        if not integrity_ok:
            print(
                "    ATENÇÃO: integridade não confirmada "
                f"({payload['rows']} lidos de {payload['rows_expected']} esperados) — ver notes no JSON."
            )
        if sha_mismatch:
            print("    ATENÇÃO: sha256 em disco difere do registrado no banco — reexecute o update.")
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

    if failures:
        print(
            f"  {len(failures)} arquivo(s) reprovado(s) em integridade/inspeção: "
            + ", ".join(sorted(failures))
        )

    valid = [p for p in payloads if not p.get("inspection_failed")]
    if args.compare and len(valid) >= 2:
        ordered = sorted(valid, key=lambda p: str(p["file"]["competencia"]))
        comparison = inspect_csv.compare_inspections(ordered[0], ordered[-1])
        out_path = inspect_csv.save_comparison(comparison, settings.metadata_dir)
        print(
            f"  comparação {comparison['competencia_a']} vs {comparison['competencia_b']}: "
            f"só em A={comparison['columns_only_in_a']}, só em B={comparison['columns_only_in_b']}, "
            f"mudanças de tipo={len(comparison['dtype_changes'])}"
        )
        print(f"    salvo em: {out_path}")
    return 1 if failures else 0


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
    p_update.add_argument(
        "--concurrency", type=_concurrency_arg, default=downloader.DEFAULT_CONCURRENCY,
        metavar="N",
        help=(
            f"faixas Range simultâneas por arquivo, 1..{downloader.MAX_CONCURRENCY} "
            f"(padrão: {downloader.DEFAULT_CONCURRENCY}; 1 = sequencial)"
        ),
    )
    p_update.add_argument("--refresh-catalog", action="store_true", help="re-busca o catálogo na fonte antes")
    p_update.set_defaults(func=cmd_update)

    p_backfill = sub.add_parser(
        "backfill",
        help="sonda URLs diretas fora da janela publicada (somente HEAD; não baixa CSV)",
    )
    p_backfill.add_argument(
        "--from", dest="from_comp", required=True, type=_competencia_arg, metavar="YYYYMM",
        help="competência inicial (inclusive)",
    )
    p_backfill.add_argument(
        "--to", dest="to_comp", required=True, type=_competencia_arg, metavar="YYYYMM",
        help="competência final (inclusive)",
    )
    p_backfill.set_defaults(func=cmd_backfill)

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
