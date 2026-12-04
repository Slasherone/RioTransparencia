"""Fase 8 — qualidade completa, auditoria ETL, dicionário, linhagem e indicadores.

Base 100% sintética (``analytics_fixtures``) + inspeções agregadas inventadas.
Nenhum CSV real é lido e nenhum nome/matrícula sintética pode aparecer nas
respostas das novas rotas.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from analytics_fixtures import DATASET, chaves_json, criar_base
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions

SENTINELA_NOME = "PESSOA_SINTETICA_01"
SENTINELA_MATRICULA = "00010001"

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


def _inspecao(competencia: str, rows: int, *, ok: bool = True) -> dict:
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
    checks = {
        "rows_match_structure": ok,
        "columns_match_structure": True,
        "no_ragged_lines": True,
        "no_truncation": True,
        "encoding_clean": True,
        "header_plausible": True,
    }
    return {
        "inspection_version": "1.2.0",
        "generated_at": "2026-01-01T00:00:00+00:00",
        "file": {
            "path": f"raw/{competencia[:4]}/{competencia[4:]}/ArquivoTC{competencia}.csv",
            "name": f"ArquivoTC{competencia}.csv",
            "competencia": competencia,
            "sha256": "a" * 64,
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
        "integrity_checks": checks,
        "integrity_ok": ok,
        "notes": [],
    }


def _cliente(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    settings.metadata_dir.mkdir(parents=True, exist_ok=True)
    for competencia, rows in DATASET:
        (settings.metadata_dir / f"inspection_{competencia}.json").write_text(
            json.dumps(_inspecao(competencia, len(rows))), encoding="utf-8"
        )
    return TestClient(create_app(settings))


@pytest.fixture()
def cliente_fase8(tmp_path: Path):
    client = _cliente(tmp_path)
    try:
        yield client
    finally:
        reset_sessions()


def _chaves(obj) -> set[str]:
    return {chave.lower() for chave in chaves_json(obj)}


def test_qualidade_completa_tem_indicadores_e_colunas(cliente_fase8: TestClient):
    resposta = cliente_fase8.get("/api/qualidade")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert len(corpo["indicadores"]) == 7
    ids = {item["id"] for item in corpo["indicadores"]}
    assert ids == {
        "qualidade.integridade_arquivo",
        "qualidade.completude",
        "qualidade.unicidade",
        "qualidade.consistencia",
        "qualidade.atualidade",
        "qualidade.estabilidade_schema",
        "qualidade.cobertura_historica",
    }
    integridade = next(i for i in corpo["indicadores"] if i["id"] == "qualidade.integridade_arquivo")
    assert integridade["status"] == "avaliado"
    assert integridade["taxa"] == 1.0

    assert len(corpo["colunas"]) == len(COLUNAS)
    nomes = {item["campo"] for item in corpo["colunas"]}
    assert nomes == set(COLUNAS)
    assert all(item["competencias_avaliadas"] == len(DATASET) for item in corpo["colunas"])


def test_qualidade_nao_expoe_dados_pessoais(cliente_fase8: TestClient):
    resposta = cliente_fase8.get("/api/qualidade")
    assert SENTINELA_NOME not in resposta.text
    assert SENTINELA_MATRICULA not in resposta.text
    proibidas = {"nome", "matricula", "cpf", "cnpj", "rg", "valor", "valores", "remuneracao"}
    assert _chaves(resposta.json()).isdisjoint(proibidas)


def test_auditoria_etl_lista_e_detalha(cliente_fase8: TestClient):
    listagem = cliente_fase8.get("/api/etl/auditoria?limit=10")
    assert listagem.status_code == 200
    corpo = listagem.json()
    assert corpo["total"] >= 1
    assert corpo["runs"]
    run = corpo["runs"][0]
    assert run["run_id"]
    assert run["competencias_total"] >= 1

    detalhe = cliente_fase8.get(f"/api/etl/auditoria/{run['run_id']}")
    assert detalhe.status_code == 200
    dados = detalhe.json()
    assert dados["run"]["run_id"] == run["run_id"]
    assert len(dados["competencias"]) == run["competencias_total"]
    assert dados["publicacao"], "ponteiro publicado deveria listar as competências"
    assert all(item["consistente"] is True for item in dados["publicacao"])

    assert cliente_fase8.get("/api/etl/auditoria/inexistente").status_code == 404


def test_auditoria_etl_tolerante_a_banco_ausente(tmp_path: Path):
    settings = Settings(data_dir=tmp_path / "vazio")
    client = TestClient(create_app(settings))
    resposta = client.get("/api/etl/auditoria")
    assert resposta.status_code == 200
    assert resposta.json()["runs"] == []
    assert resposta.json()["avisos"] == ["banco_ausente"]


def test_dicionario_versionado(cliente_fase8: TestClient):
    resposta = cliente_fase8.get("/api/dicionario")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["versao"] == 1
    campos = {item["campo"]: item for item in corpo["campos"]}
    assert "MATRICULA" in campos
    assert campos["MATRICULA"]["sensivel"] is True
    assert "valor_liquido" in campos
    assert len(campos) >= 30


def test_linhagem_completa(cliente_fase8: TestClient):
    resposta = cliente_fase8.get("/api/linhagem?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()
    etapas = {item["etapa"]: item for item in corpo["etapas"]}
    assert [e["etapa"] for e in corpo["etapas"]] == [
        "fonte",
        "arquivo_bruto",
        "inspecao",
        "staging",
        "build",
        "publicacao",
        "registro_operacional",
    ]
    assert all(item["status"] == "presente" for item in etapas.values())
    assert corpo["indicadores"], "a linhagem deve apontar para os indicadores aplicáveis"
    assert corpo["avisos"] == []


def test_linhagem_parametro_invalido(cliente_fase8: TestClient):
    assert cliente_fase8.get("/api/linhagem?competencia=2026").status_code == 422


def test_registro_de_indicadores(cliente_fase8: TestClient):
    resposta = cliente_fase8.get("/api/indicadores")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["registro"]["versao"] == 1
    assert corpo["total"] == len(corpo["indicadores"]) == 22
    chaves = {item["id"] for item in corpo["indicadores"]}
    assert "base.resumo" in chaves
    assert "qualidade.completude" in chaves

    um = cliente_fase8.get("/api/indicadores/base.resumo")
    assert um.status_code == 200
    assert um.json()["chave"] == "base.resumo@1"
    assert um.json()["conjunto"] == "folha_mensal@1"

    assert cliente_fase8.get("/api/indicadores/nao.existe").status_code == 404
