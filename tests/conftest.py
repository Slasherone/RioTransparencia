"""Fixtures compartilhadas dos testes de API analítica.

A fixture ``cliente`` monta uma base 100% sintética pelo pipeline ETL e fecha
as sessões DuckDB no teardown, para que nenhum teste compartilhe cache/sessão
com outro diretório de dados.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from analytics_fixtures import criar_base
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions


@pytest.fixture()
def cliente(tmp_path: Path):
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    client = TestClient(create_app(settings))
    try:
        yield client
    finally:
        reset_sessions()
