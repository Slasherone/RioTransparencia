"""``/api/configuracoes/faixas`` — persistência, versão e validação."""

from __future__ import annotations

import pytest


def test_faixas_padrao_quando_nunca_configuradas(cliente) -> None:
    corpo = cliente.get("/api/configuracoes/faixas").json()
    assert corpo == {
        "chave": "faixas_remuneracao",
        "faixas": ["20000.00", "30000.00", "40000.00", "50000.00"],
        "versao": 0,
        "origem": "padrao",
        "updated_at": None,
    }


def test_salvar_e_versionar_faixas(cliente) -> None:
    resposta = cliente.put(
        "/api/configuracoes/faixas",
        json={"faixas": ["15000", "25000.5", "40000"]},
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["faixas"] == ["15000.00", "25000.50", "40000.00"]
    assert corpo["versao"] == 1
    assert corpo["origem"] == "configurado"
    assert corpo["updated_at"]

    segunda = cliente.put(
        "/api/configuracoes/faixas",
        json={"faixas": ["10000", "20000"]},
    ).json()
    assert segunda["versao"] == 2
    assert cliente.get("/api/configuracoes/faixas").json()["faixas"] == [
        "10000.00",
        "20000.00",
    ]


@pytest.mark.parametrize(
    "faixas",
    [
        [],
        ["20000", "10000"],
        ["20000", "20000"],
        ["-1", "10000"],
        ["0", "10000"],
        ["abc"],
        ["1" * 13],
        [str(10000 + index) for index in range(11)],
    ],
)
def test_faixas_invalidas_retornam_422(cliente, faixas) -> None:
    resposta = cliente.put("/api/configuracoes/faixas", json={"faixas": faixas})
    assert resposta.status_code == 422
    corpo = resposta.json()
    if "campo" in corpo:
        assert corpo["campo"] == "faixas"


def test_corpo_extra_ou_ausente_e_rejeitado(cliente) -> None:
    assert cliente.put("/api/configuracoes/faixas", json={}).status_code == 422
    assert (
        cliente.put(
            "/api/configuracoes/faixas",
            json={"faixas": ["10000"], "extra": True},
        ).status_code
        == 422
    )
