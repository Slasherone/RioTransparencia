"""IPCA: parsing, armazenamento, fator e deflação (sem rede real)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from riotransparencia.analytics import ipca
from riotransparencia.core.config import Settings


class _RespostaFalsa:
    status_code = 200

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


class _SessaoFalsa:
    def __init__(self, payload):
        self._payload = payload
        self.chamadas = 0

    def get(self, *args, **kwargs):
        self.chamadas += 1
        return _RespostaFalsa(self._payload)


def _payload(serie: dict[str, str]) -> list[dict]:
    return [
        {
            "id": "2266",
            "variavel": "IPCA - Número-índice",
            "resultados": [{"series": [{"serie": serie}]}],
        }
    ]


def _serie_sintetica() -> dict[str, Decimal]:
    return {
        "202512": Decimal(100),
        "202601": Decimal(101),
        "202602": Decimal(102),
        "202603": Decimal(103),
    }


def test_parse_payload_e_fator() -> None:
    serie = ipca._parse_payload(
        _payload({"202601": "101.0", "202602": "102.0", "202603": "103.0"})
    )
    assert serie["202603"] == Decimal("103.0")
    carregada = ipca.IpcaSerie(
        id="teste",
        fonte="teste",
        url="teste",
        obtido_em="2026-01-01T00:00:00+00:00",
        sha256="x",
        serie=serie,
    )
    assert ipca.fator(carregada, "202601", "202603") == Decimal("1.019801980198")
    assert ipca.deflacionar(Decimal("174000.00"), Decimal("1.019801980198")) == Decimal(
        "177445.54"
    )


def test_parse_payload_ignora_placeholders() -> None:
    serie = ipca._parse_payload(
        _payload({"202601": "101.0", "202602": "-", "202603": "...", "202604": ""})
    )
    assert serie == {"202601": Decimal("101.0")}


def test_parse_payload_invalido() -> None:
    with pytest.raises(ipca.IpcaIndisponivel):
        ipca._parse_payload([])
    with pytest.raises(ipca.IpcaIndisponivel):
        ipca._parse_payload(_payload({"202601": "0"}))


def test_salvar_carregar_roundtrip(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    metadados = ipca.salvar(settings, _serie_sintetica(), obtido_em="2026-11-26T00:00:00+00:00")
    assert metadados["primeiro"] == "202512"
    assert metadados["ultimo"] == "202603"
    carregada = ipca.carregar(settings)
    assert carregada is not None
    assert carregada.serie["202601"] == Decimal(101)
    assert carregada.sha256 == metadados["sha256"]


def test_carregar_arquivo_invalido_nao_derruba(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    caminho = ipca.caminho_serie(settings)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"serie": {"202601": "abc"}}), encoding="utf-8")
    assert ipca.carregar(settings) is None


def test_atualizar_com_sessao_injetada(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    sessao = _SessaoFalsa(_payload({"202601": "101.0", "202602": "102.0"}))
    resultado = ipca.atualizar(settings, session=sessao)
    assert sessao.chamadas == 1
    assert resultado["competencias"] == 2
    assert ipca.carregar(settings) is not None


def test_fator_fora_da_serie() -> None:
    carregada = ipca.IpcaSerie(
        id="teste",
        fonte="teste",
        url="teste",
        obtido_em="",
        sha256="",
        serie={"202601": Decimal(101)},
    )
    with pytest.raises(ipca.IpcaIndisponivel):
        ipca.fator(carregada, "202601", "202603")
