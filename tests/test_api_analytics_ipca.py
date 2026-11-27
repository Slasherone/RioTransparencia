"""IPCA nas rotas históricas: correção real, referência e fallback nominal."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from analytics_fixtures import criar_base
from fastapi.testclient import TestClient

from riotransparencia.analytics import ipca
from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions


def _gravar_serie(settings: Settings) -> None:
    ipca.salvar(
        settings,
        {
            "202512": Decimal(100),
            "202601": Decimal(101),
            "202602": Decimal(102),
            "202603": Decimal(103),
        },
        obtido_em="2026-11-26T00:00:00+00:00",
    )


@pytest.fixture()
def cliente_com_ipca(tmp_path: Path):
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    _gravar_serie(settings)
    client = TestClient(create_app(settings))
    try:
        yield client
    finally:
        reset_sessions()


def test_serie_real_corrige_pela_referencia(cliente_com_ipca) -> None:
    corpo = cliente_com_ipca.get(
        "/api/analytics/serie?de=202601&ate=202603&metrica=soma_bruto"
        "&precos=real&referencia=202603"
    ).json()
    correcao = corpo["correcao"]
    assert correcao["tipo"] == "real"
    assert correcao["serie"] == "sidra_1737_var2266"
    assert correcao["referencia"] == "202603"
    assert correcao["fonte"] == ipca.FONTE
    assert correcao["obtido_em"] == "2026-11-26T00:00:00+00:00"
    assert correcao["observacao"] is None
    assert isinstance(correcao["sha256"], str) and len(correcao["sha256"]) == 64
    assert [ponto["valor"] for ponto in corpo["pontos"]] == [
        "177445.54",
        "119156.86",
        "111000.00",
    ]
    assert corpo["envelope"]["filtros"]["precos"] == "real"
    assert corpo["envelope"]["filtros"]["referencia"] == "202603"


def test_serie_sem_ipca_volta_nominal_com_aviso(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/serie?de=202601&ate=202603&metrica=soma_bruto&precos=real"
    ).json()
    assert corpo["correcao"]["tipo"] == "nominal"
    assert corpo["correcao"]["observacao"] == "serie_ipca_indisponivel"
    assert "ipca_indisponivel" in corpo["avisos"]
    assert [ponto["valor"] for ponto in corpo["pontos"]] == [
        "174000.00",
        "118000.00",
        "111000.00",
    ]


def test_serie_contagem_nominal_nao_emite_aviso_de_ipca(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/serie?de=202601&ate=202603&metrica=registros"
    ).json()
    assert corpo["correcao"]["tipo"] == "nominal"
    assert corpo["correcao"]["observacao"] is None
    assert corpo["avisos"] == []


def test_serie_contagem_ignora_correcao(cliente) -> None:
    corpo = cliente.get(
        "/api/analytics/serie?de=202601&ate=202603&metrica=registros&precos=real"
    ).json()
    assert corpo["correcao"]["tipo"] == "nominal"
    assert corpo["correcao"]["observacao"] == "correcao_nao_aplicavel_a_contagem"
    assert "correcao_ignorada_para_contagem" in corpo["avisos"]


def test_evolucao_orgao_real(cliente_com_ipca) -> None:
    corpo = cliente_com_ipca.get(
        "/api/analytics/evolucao-orgao?de=202601&ate=202603&orgaos=NAO-MAPEADO"
        "&metrica=soma_bruto&precos=real&referencia=202603"
    ).json()
    assert corpo["correcao"]["tipo"] == "real"
    serie = corpo["series"][0]
    assert [ponto["valor"] for ponto in serie["pontos"]] == [
        "177445.54",
        "119156.86",
        "111000.00",
    ]


def test_evolucao_tipo_real(cliente_com_ipca) -> None:
    corpo = cliente_com_ipca.get(
        "/api/analytics/evolucao-tipo?de=202601&ate=202603&tipos=NORMAL"
        "&metrica=soma_bruto&precos=real&referencia=202603"
    ).json()
    assert corpo["correcao"]["tipo"] == "real"
    assert [ponto["valor"] for ponto in corpo["series"][0]["pontos"]] == [
        "177445.54",
        "119156.86",
        "111000.00",
    ]


def test_referencia_invalida_retorna_422(cliente_com_ipca) -> None:
    resposta = cliente_com_ipca.get(
        "/api/analytics/serie?de=202601&ate=202603&precos=real&referencia=2026-03"
    )
    assert resposta.status_code == 422


def test_referencia_fora_da_serie_volta_nominal(cliente_com_ipca) -> None:
    corpo = cliente_com_ipca.get(
        "/api/analytics/serie?de=202601&ate=202603&metrica=soma_bruto"
        "&precos=real&referencia=202512"
    ).json()
    assert corpo["correcao"]["tipo"] == "real"

    corpo = cliente_com_ipca.get(
        "/api/analytics/serie?de=202601&ate=202603&metrica=soma_bruto"
        "&precos=real&referencia=202612"
    ).json()
    assert corpo["correcao"]["tipo"] == "nominal"
    assert corpo["correcao"]["observacao"] == "serie_ipca_indisponivel"
