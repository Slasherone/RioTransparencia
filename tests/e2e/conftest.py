"""Fixtures E2E: API real em thread + base sintética + navegador Playwright."""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from analytics_fixtures import DATASET, criar_base

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions

COLUNAS = [
    "NOME",
    "MATRICULA",
    "SIGLA_UA",
    "TIPO_FOLHA",
    "REMUNERAÇÃO BRUTA",
    "DESCONTOS DE PREVIDÊNCIA",
    "DESCONTOS DE IR",
    "OUTROS DESCONTOS",
    "DESCONTOS EXCEDENTE DE TETO",
    "REMUNERAÇÃO LÍQUIDA",
]


def _inspecao(competencia: str, rows: int) -> dict:
    colunas = [
        {
            "index": indice,
            "name": campo,
            "inferred_type": "String" if campo in {"NOME", "MATRICULA", "SIGLA_UA", "TIPO_FOLHA"} else "Decimal",
            "null_count": 0,
            "empty_string_count": 0,
            "missing_count": 0,
            "missing_rate": 0.0,
            "unique_count": max(1, rows // 2),
            "min_length": 1,
            "max_length": 20,
            "patterns": {"decimal_br": 1.0} if "REMUNERA" in campo or "DESCONTO" in campo else {},
            "numeric_min": None,
            "numeric_max": None,
            "numeric_extremes_suppressed": True,
        }
        for indice, campo in enumerate(COLUNAS)
    ]
    return {
        "inspection_version": "1.2.0",
        "generated_at": "2026-01-01T00:00:00+00:00",
        "file": {
            "path": f"raw/{competencia[:4]}/{competencia[4:]}/ArquivoTC{competencia}.csv",
            "name": f"ArquivoTC{competencia}.csv",
            "competencia": competencia,
            "sha256": "b" * 64,
            "size_bytes": 1000,
        },
        "format": {"encoding": "cp1252", "delimiter": ";", "quote_char": None},
        "structure": {
            "physical_lines": rows + 1,
            "blank_lines": 0,
            "non_empty_lines": rows + 1,
            "field_count_distribution": {"10": rows + 1},
            "distinct_field_counts": 1,
            "ragged": False,
            "double_quote_chars": 2,
            "double_quote_lines": 2,
        },
        "rows": rows,
        "rows_expected": rows,
        "columns": colunas,
        "duplicates": {"rows_involved": 0, "groups": 0, "redundant_rows": 0},
        "integrity_checks": {
            "rows_match_structure": True,
            "columns_match_structure": True,
            "no_ragged_lines": True,
            "no_truncation": True,
            "encoding_clean": True,
            "header_plausible": True,
        },
        "integrity_ok": True,
        "notes": [],
    }


def _porta_livre() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def endereco(tmp_path_factory):
    """Sobe a API em thread com base sintética e devolve a URL base."""
    import uvicorn

    settings = Settings(data_dir=tmp_path_factory.mktemp("e2e") / "data")
    criar_base(settings)
    settings.metadata_dir.mkdir(parents=True, exist_ok=True)
    for competencia, rows in DATASET:
        (settings.metadata_dir / f"inspection_{competencia}.json").write_text(
            json.dumps(_inspecao(competencia, len(rows))), encoding="utf-8"
        )

    app = create_app(settings)
    porta = _porta_livre()
    config = uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning")
    servidor = uvicorn.Server(config)
    thread = threading.Thread(target=servidor.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{porta}"
    for _ in range(120):
        try:
            with urllib.request.urlopen(f"{base}/api/health", timeout=1) as resposta:
                if resposta.status == 200:
                    break
        except OSError:
            time.sleep(0.1)
    else:
        servidor.should_exit = True
        raise RuntimeError("a API E2E não subiu")

    try:
        yield base
    finally:
        servidor.should_exit = True
        thread.join(timeout=10)
        reset_sessions()


@pytest.fixture()
def sem_erros_js(page):
    """Coleta erros de página e falha o teste se houver exceção JavaScript."""
    erros: list[str] = []
    page.on("pageerror", lambda erro: erros.append(str(erro)))
    yield erros
    assert erros == [], f"erros JavaScript: {erros}"
