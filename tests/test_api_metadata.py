"""Contrato, paginação, tolerância a falhas e privacidade dos endpoints de metadados.

Todos os dados são sintéticos (diretório temporário). Nenhum CSV real é lido.
"""

from __future__ import annotations

import json
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.api.repositories.inspections import InspectionRepository
from riotransparencia.core.config import Settings
from riotransparencia.ingest.registry import (
    DDL_DOWNLOAD_HISTORY,
    DDL_FILES,
    DDL_FILES_IDX,
    DDL_HISTORY_IDX,
)

DATA_PESSOAL_SENTINELA = "MARIA_SINTETICA_SOUZA"
MATRICULA_SENTINELA = "99887766"

COLUNAS = [
    "NOME",
    "MATRICULA",
    "SIGLA_UA",
    "TIPO_FOLHA",
    "REMUNERACAO BRUTA",
    "DESCONTOS DE PREVIDENCIA",
    "DESCONTOS DE IR",
    "OUTROS DESCONTOS",
    "DESCONTOS EXCEDENTE DE TETO",
    "REMUNERACAO LIQUIDA",
]

TAMANHOS = {"202401": 1000, "202402": 2000, "202403": 3000, "202404": 4000, "202405": 500}


def _inspecao(
    competencia: str,
    rows: int,
    *,
    ok: bool = True,
    missing: dict[str, int] | None = None,
    grupos: int = 0,
) -> dict:
    """Relatório de inspeção sintético com apenas metadados agregados."""
    missing = missing or {}
    colunas = []
    for indice, nome in enumerate(COLUNAS):
        ausentes = int(missing.get(nome, 0))
        colunas.append(
            {
                "index": indice,
                "name": nome,
                "inferred_type": "String",
                "null_count": ausentes,
                "empty_string_count": 0,
                "missing_count": ausentes,
                "missing_rate": (ausentes / rows) if rows else 0.0,
                "unique_count": 1,
                "min_length": 0,
                "max_length": 10,
                "patterns": {},
                "numeric_min": None,
                "numeric_max": None,
                "numeric_extremes_suppressed": True,
            }
        )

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
        "tool_versions": {"python": "3.14.0", "polars": "2.2.0"},
        "file": {
            "path": f"raw/{competencia[:4]}/{competencia[4:]}/ArquivoTC{competencia}.csv",
            "name": f"ArquivoTC{competencia}.csv",
            "competencia": competencia,
            "sha256": competencia * 8,
            "size_bytes": TAMANHOS[competencia],
            "registry_sha256": competencia * 8,
            "registry_size_bytes": TAMANHOS[competencia],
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
        "duplicates": {"rows_involved": grupos * 2, "groups": grupos, "redundant_rows": grupos},
        "integrity_checks": checks,
        "integrity_ok": ok,
        "notes": ["nota sintetica agregada; sem dados pessoais."],
    }


def _criar_csv(settings: Settings, competencia: str) -> None:
    """CSV sintético com sentinelas pessoais, para provar que não vazam."""
    destino = (
        settings.data_dir
        / "raw"
        / competencia[:4]
        / competencia[4:]
        / f"ArquivoTC{competencia}.csv"
    )
    destino.parent.mkdir(parents=True, exist_ok=True)
    tamanho = TAMANHOS[competencia]
    conteudo = f"{DATA_PESSOAL_SENTINELA};{MATRICULA_SENTINELA};" + ("x" * tamanho)
    destino.write_text(conteudo[:tamanho].ljust(tamanho, "x"), encoding="cp1252")


def _criar_base(settings: Settings) -> None:
    settings.ensure_dirs()
    metadata = settings.metadata_dir

    oficial = [
        {
            "url": f"https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC{c}.csv",
            "competencia": c,
            "display_name": f"ArquivoTC{c}.csv",
        }
        for c in ("202401", "202402", "202403", "202404")
    ]
    (metadata / "catalog_latest.json").write_text(
        json.dumps({"entries": oficial}), encoding="utf-8"
    )
    (metadata / "catalog_extra.json").write_text(
        json.dumps(
            {
                "origin": "direct-probe",
                "entries": [
                    {
                        "competencia": "202405",
                        "url": "https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC202405.csv",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    for competencia in TAMANHOS:
        _criar_csv(settings, competencia)

    (metadata / "inspection_202401.json").write_text(
        json.dumps(_inspecao("202401", 100, missing={"NOME": 5})), encoding="utf-8"
    )
    (metadata / "inspection_202402.json").write_text(
        json.dumps(
            _inspecao(
                "202402",
                200,
                ok=False,
                missing={"NOME": 7, "MATRICULA": 3},
                grupos=2,
            )
        ),
        encoding="utf-8",
    )
    # 202403: arquivo existe na base, inspeção ausente.
    (metadata / "inspection_202404.json").write_text("{ nao e json", encoding="utf-8")
    (metadata / "inspection_202405.json").write_text(
        json.dumps(_inspecao("202405", 50)), encoding="utf-8"
    )

    conn = sqlite3.connect(settings.db_path)
    try:
        for ddl in (DDL_FILES, DDL_FILES_IDX, DDL_DOWNLOAD_HISTORY, DDL_HISTORY_IDX):
            conn.execute(ddl)

        ids: dict[str, int] = {}
        for competencia, tamanho in TAMANHOS.items():
            if competencia == "202405":
                continue
            cursor = conn.execute(
                """
                INSERT INTO files (url, competencia, path, sha256, size_bytes, collected_at,
                                   etag, last_modified, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'downloaded', ?, ?)
                """,
                (
                    f"https://contrachequedoc.rio.gov.br/repositorio/ArquivoTC{competencia}.csv",
                    competencia,
                    f"raw/{competencia[:4]}/{competencia[4:]}/ArquivoTC{competencia}.csv",
                    competencia * 8,
                    tamanho,
                    f"2026-{competencia[4:]}-10T10:00:00+00:00",
                    f"etag-{competencia}",
                    "Thu, 01 Jan 2026 00:00:00 GMT",
                    "2026-01-01T00:00:00+00:00",
                    "2026-01-01T00:00:00+00:00",
                ),
            )
            ids[competencia] = int(cursor.lastrowid)

        historico = [
            # 202401: falha seguida de sucesso.
            (
                ids["202401"],
                "2026-01-09T09:00:00+00:00",
                "2026-01-09T09:01:00+00:00",
                None,
                0,
                2,
                "ConnectionError: timeout sintetico",
            ),
            (
                ids["202401"],
                "2026-01-10T10:00:00+00:00",
                "2026-01-10T10:01:00+00:00",
                206,
                1000,
                4,
                None,
            ),
            (
                ids["202402"],
                "2026-02-10T10:00:00+00:00",
                "2026-02-10T10:01:00+00:00",
                304,
                0,
                1,
                None,
            ),
            (
                ids["202403"],
                "2026-03-10T10:00:00+00:00",
                "2026-03-10T10:01:00+00:00",
                500,
                0,
                3,
                "HTTPError: 500 sintetico",
            ),
        ]
        for file_id, iniciou, terminou, status, baixados, tentativas, erro in historico:
            conn.execute(
                """
                INSERT INTO download_history
                    (file_id, started_at, finished_at, http_status, bytes_downloaded,
                     attempts, bytes_partial, error)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (file_id, iniciou, terminou, status, baixados, tentativas, erro),
            )
        conn.commit()
    finally:
        conn.close()


def _cliente(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


@pytest.fixture()
def client(tmp_path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data")
    _criar_base(settings)
    return _cliente(settings)


def _chaves(obj) -> list[str]:
    encontradas: list[str] = []
    if isinstance(obj, dict):
        for chave, valor in obj.items():
            encontradas.append(str(chave))
            encontradas.extend(_chaves(valor))
    elif isinstance(obj, list):
        for valor in obj:
            encontradas.extend(_chaves(valor))
    return encontradas


# ---------------------------------------------------------------- competências
def test_lista_competencias_ordenada_e_com_avisos(client):
    resposta = client.get("/api/competencias")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["total"] == 5
    assert [item["competencia"] for item in corpo["competencias"]] == [
        "202401",
        "202402",
        "202403",
        "202404",
        "202405",
    ]
    assert "inspecao_ausente:202403" in corpo["avisos"]
    assert "inspecao_corrompida:202404" in corpo["avisos"]

    por_comp = {item["competencia"]: item for item in corpo["competencias"]}
    primeiro = por_comp["202401"]
    assert primeiro["status"] == "downloaded"
    assert primeiro["size_bytes"] == 1000
    assert primeiro["sha256"] == "20240120"
    assert primeiro["origem"] == "catalogo"
    assert primeiro["inspecao"] == {
        "rows": 100,
        "integrity_ok": True,
        "checks_falhos": [],
    }

    segundo = por_comp["202402"]
    assert segundo["inspecao"]["integrity_ok"] is False
    assert segundo["inspecao"]["checks_falhos"] == ["rows_match_structure"]

    assert por_comp["202403"]["inspecao"] is None
    assert por_comp["202404"]["inspecao"] is None

    # Competência apenas com inspeção (sem linha em ``files``).
    quinto = por_comp["202405"]
    assert quinto["status"] is None
    assert quinto["size_bytes"] == 500
    assert quinto["sha256"] == "20240520"
    assert quinto["origem"] == "backfill"
    assert quinto["inspecao"]["rows"] == 50


def test_detalhe_competencia(client):
    resposta = client.get("/api/competencias/202401")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["competencia"] == "202401"
    assert corpo["status"] == "downloaded"
    assert corpo["sha256"] == "202401" * 8
    assert corpo["sha256_curto"] == "20240120"
    assert corpo["size_bytes"] == 1000
    assert corpo["origem"] == "catalogo"
    assert corpo["url"].endswith("ArquivoTC202401.csv")
    assert corpo["etag"] == "etag-202401"

    inspecao = corpo["inspecao"]
    assert inspecao["rows"] == 100
    assert inspecao["rows_expected"] == 100
    assert inspecao["integrity_ok"] is True
    assert inspecao["integrity_checks"]["rows_match_structure"] is True
    assert inspecao["checks_falhos"] == []
    assert inspecao["notes"] == ["nota sintetica agregada; sem dados pessoais."]
    assert inspecao["structure"]["physical_lines"] == 101
    assert inspecao["structure"]["field_count_distribution"] == {"10": 101}
    assert inspecao["duplicidades"]["groups"] == 0

    historico = corpo["historico"]
    assert historico["tentativas"] == 2
    assert historico["sucessos"] == 1
    assert historico["falhas"] == 1
    assert historico["por_status_http"] == {"206": 1}
    assert historico["bytes_baixados"] == 1000
    assert historico["primeira_tentativa_em"] == "2026-01-09T09:00:00+00:00"
    assert historico["ultima_falha_em"] == "2026-01-09T09:01:00+00:00"
    assert corpo["avisos"] == []


def test_detalhe_sem_inspecao_e_corrompida(client):
    ausente = client.get("/api/competencias/202403")
    assert ausente.status_code == 200
    assert ausente.json()["inspecao"] is None
    assert "inspecao_ausente:202403" in ausente.json()["avisos"]

    corrompida = client.get("/api/competencias/202404")
    assert corrompida.status_code == 200
    assert corrompida.json()["inspecao"] is None
    assert "inspecao_corrompida:202404" in corrompida.json()["avisos"]


def test_detalhe_404_e_formato_invalido(client):
    resposta = client.get("/api/competencias/209912")
    assert resposta.status_code == 404
    corpo = resposta.json()
    assert corpo["tipo"] == "nao_encontrado"
    assert corpo["campo"] == "competencia"
    assert corpo["correlation_id"]

    invalida = client.get("/api/competencias/nao-e-competencia")
    assert invalida.status_code == 422


# ---------------------------------------------------------------- atualizações
def test_atualizacoes_paginacao(client):
    completa = client.get("/api/atualizacoes?limit=10&offset=0")
    assert completa.status_code == 200
    corpo = completa.json()
    assert corpo["total"] == 4
    assert corpo["limit"] == 10
    assert corpo["offset"] == 0
    ids = [item["id"] for item in corpo["itens"]]
    assert ids == sorted(ids, reverse=True)
    assert corpo["avisos"] == []

    pagina = client.get("/api/atualizacoes?limit=2&offset=2").json()
    assert pagina["total"] == 4
    assert [item["id"] for item in pagina["itens"]] == ids[2:4]

    vazia = client.get("/api/atualizacoes?limit=2&offset=4").json()
    assert vazia["total"] == 4
    assert vazia["itens"] == []

    erro = completa.json()["itens"][0]
    assert erro["competencia"] == "202403"
    assert erro["error"] == "HTTPError: 500 sintetico"
    assert erro["started_at"] == "2026-03-10T10:00:00+00:00"
    assert erro["finished_at"] == "2026-03-10T10:01:00+00:00"
    assert erro["http_status"] == 500
    assert erro["attempts"] == 3


@pytest.mark.parametrize(
    "query",
    ["limit=0", "limit=201", "offset=-1", "limit=abc"],
)
def test_atualizacoes_parametros_invalidos(client, query):
    assert client.get(f"/api/atualizacoes?{query}").status_code == 422


# ------------------------------------------------------------------ base/resumo
def test_base_resumo(client):
    resposta = client.get("/api/base/resumo")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["n_competencias"] == 5
    assert corpo["periodo"] == {"minimo": "202401", "maximo": "202405"}
    assert corpo["bytes_totais_disco"] == sum(TAMANHOS.values())
    assert corpo["n_registros"] == 350
    assert corpo["n_competencias_integridade_falha"] == 1
    assert corpo["ultima_coleta_sucesso"] == "2026-04-10T10:00:00+00:00"
    assert corpo["qualidade"] == {
        "competencias_integras": 2,
        "competencias_com_inspecao": 3,
        "competencias_sem_inspecao": 2,
        "taxa_integridade": round(2 / 3, 6),
    }
    assert corpo["avisos"] == ["inspecao_corrompida:202404"]


# --------------------------------------------------------------------- qualidade
def test_qualidade(client):
    resposta = client.get("/api/qualidade")
    assert resposta.status_code == 200
    corpo = resposta.json()

    global_ = corpo["resumo_global"]
    assert global_["competencias_com_inspecao"] == 3
    assert global_["competencias_integras"] == 2
    assert global_["taxa_integridade"] == round(2 / 3, 6)
    assert global_["rows_total"] == 350
    assert global_["rows_media"] == round(350 / 3, 2)
    assert global_["duplicidades_grupos_total"] == 2
    assert global_["duplicidades_linhas_redundantes_total"] == 2
    assert global_["duplicidades_rows_involved_total"] == 4
    assert global_["missing_total"] == 15
    assert global_["taxa_missing_global"] == round(15 / (350 * len(COLUNAS)), 6)
    assert global_["checks_falhos_total"] == {"rows_match_structure": 1}

    colunas = {item["coluna"]: item for item in corpo["missing_por_coluna"]}
    assert len(colunas) == len(COLUNAS)
    assert colunas["NOME"] == {
        "coluna": "NOME",
        "missing_total": 12,
        "missing_rate_media": round((0.05 + 0.035 + 0.0) / 3, 6),
        "competencias_afetadas": 2,
    }
    assert colunas["MATRICULA"]["missing_total"] == 3
    assert colunas["MATRICULA"]["competencias_afetadas"] == 1

    comps = {item["competencia"]: item for item in corpo["competencias"]}
    assert list(comps) == ["202401", "202402", "202405"]
    assert comps["202402"]["missing_total"] == 10
    assert {item["coluna"] for item in comps["202402"]["colunas_com_missing"]} == {
        "NOME",
        "MATRICULA",
    }
    assert comps["202402"]["duplicidades"]["groups"] == 2
    assert comps["202402"]["integrity_checks"]["rows_match_structure"] is False
    assert comps["202402"]["checks_falhos"] == ["rows_match_structure"]

    assert corpo["competencias_sem_inspecao"] == ["202403", "202404"]
    assert corpo["avisos"] == [
        "inspecao_ausente:202403",
        "inspecao_corrompida:202404",
    ]


# ------------------------------------------------------------------- banco vazio
def test_banco_e_metadados_ausentes(tmp_path):
    settings = Settings(data_dir=tmp_path / "data")
    client = _cliente(settings)

    competencias = client.get("/api/competencias").json()
    assert competencias["total"] == 0
    assert competencias["competencias"] == []
    assert competencias["avisos"] == ["banco_ausente"]

    atualizacoes = client.get("/api/atualizacoes").json()
    assert atualizacoes["total"] == 0
    assert atualizacoes["itens"] == []
    assert atualizacoes["avisos"] == ["banco_ausente"]

    resumo = client.get("/api/base/resumo").json()
    assert resumo["n_competencias"] == 0
    assert resumo["periodo"] == {"minimo": None, "maximo": None}
    assert resumo["bytes_totais_disco"] == 0
    assert resumo["n_registros"] == 0
    assert resumo["n_competencias_integridade_falha"] == 0
    assert resumo["ultima_coleta_sucesso"] is None
    assert resumo["qualidade"]["taxa_integridade"] is None
    assert resumo["avisos"] == ["banco_ausente"]

    qualidade = client.get("/api/qualidade").json()
    assert qualidade["competencias"] == []
    assert qualidade["missing_por_coluna"] == []
    assert qualidade["competencias_sem_inspecao"] == []
    assert qualidade["resumo_global"]["rows_total"] == 0
    assert qualidade["resumo_global"]["taxa_integridade"] is None
    assert qualidade["avisos"] == ["banco_ausente"]

    status = client.get("/api/status").json()
    assert status["db_exists"] is False
    assert status["arquivos_registrados"] == 0


def test_banco_existente_sem_tabelas(tmp_path):
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    settings.db_path.touch()
    client = _cliente(settings)

    competencias = client.get("/api/competencias").json()
    assert competencias["total"] == 0
    assert competencias["avisos"] == ["banco_sem_tabelas"]

    atualizacoes = client.get("/api/atualizacoes").json()
    assert atualizacoes["total"] == 0
    assert atualizacoes["avisos"] == ["banco_sem_tabelas"]

    resumo = client.get("/api/base/resumo").json()
    assert resumo["n_competencias"] == 0
    assert resumo["avisos"] == ["banco_sem_tabelas"]


def test_status_enriquecido(client):
    status = client.get("/api/status").json()
    assert status["dirs_ready"] is True
    assert status["db_exists"] is True
    assert status["arquivos_registrados"] == 4
    assert status["competencias_registradas"] == 4
    assert status["bytes_registrados"] == 10000
    assert status["ultima_coleta"] == "2026-02-10T10:01:00+00:00"


# --------------------------------------------------------------------- privacidade
_ROTAS_PRIVADAS = [
    "/api/competencias",
    "/api/competencias/202401",
    "/api/atualizacoes",
    "/api/base/resumo",
    "/api/qualidade",
]

_CHAVES_PROIBIDAS = {
    "nome",
    "matricula",
    "cpf",
    "cnpj",
    "rg",
    "valor",
    "valores",
    "remuneracao",
    "contracheque",
}


@pytest.mark.parametrize("rota", _ROTAS_PRIVADAS)
def test_respostas_nao_expoem_dados_pessoais(client, rota):
    resposta = client.get(rota)
    assert resposta.status_code == 200

    # Nenhum valor sintético de linha (nome/matrícula) aparece no corpo.
    assert DATA_PESSOAL_SENTINELA not in resposta.text
    assert MATRICULA_SENTINELA not in resposta.text

    # Nenhuma chave de dado pessoal, em nenhum nível do JSON.
    chaves = {chave.lower() for chave in _chaves(resposta.json())}
    assert chaves.isdisjoint(_CHAVES_PROIBIDAS)

    # Nenhuma lista de linhas: todos os itens de listas são objetos de metadados
    # ou escalares, nunca listas posicionais representando registros.
    corpo = resposta.json()
    for valor in corpo.values():
        if isinstance(valor, list):
            for item in valor:
                assert not isinstance(item, list)


# ------------------------------------------------------------------- cache mtime
def test_cache_invalidado_por_mtime(tmp_path):
    metadata = tmp_path / "metadata"
    metadata.mkdir(parents=True)
    caminho = metadata / "inspection_202401.json"
    caminho.write_text(json.dumps(_inspecao("202401", 10)), encoding="utf-8")

    repositorio = InspectionRepository(metadata, ttl_seconds=0.0)
    assert repositorio.snapshot().registros["202401"]["rows"] == 10

    caminho.write_text(json.dumps(_inspecao("202401", 20)), encoding="utf-8")
    stat = caminho.stat()
    os.utime(caminho, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    assert repositorio.snapshot().registros["202401"]["rows"] == 20
