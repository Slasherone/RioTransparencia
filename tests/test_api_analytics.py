"""Contrato, validação, privacidade e precisão das rotas analíticas.

Dados 100% sintéticos, construídos pelo próprio pipeline ETL em diretório
temporário (sem rede e sem CSV real). Os sentinelas de nome/matrícula permitem
provar que as rotas agregadas não devolvem linhas individuais e que apenas o
ranking é a porta detalhada (D023).
"""

from __future__ import annotations

import sqlite3
from itertools import pairwise
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from riotransparencia.api.main import create_app
from riotransparencia.core.config import Settings
from riotransparencia.etl.canonical import sha256_file
from riotransparencia.etl.run import build
from riotransparencia.etl.versions import CANONICAL_COLUMNS
from riotransparencia.etl.views import reset_sessions
from riotransparencia.ingest import registry

HEADER = ";".join(CANONICAL_COLUMNS)

NOME_A = "PESSOA_SINTETICA_A"
NOME_B = "PESSOA_SINTETICA_B"
NOME_C = "PESSOA_SINTETICA_C"
NOME_D = "PESSOA_SINTETICA_D"
NOME_E = "PESSOA_SINTETICA_E"
NOME_F = "PESSOA_SINTETICA_F"
NOME_G = "PESSOA_SINTETICA_G"

ROTAS_AGREGADAS = [
    "/api/analytics/resumo?competencia=202601",
    "/api/analytics/serie?de=202601&ate=202602&metrica=soma_bruto",
    "/api/analytics/distribuicao?competencia=202601",
    "/api/analytics/concentracao?competencia=202601",
    "/api/analytics/concentracao?competencia=202603",
    "/api/analytics/composicao?competencia=202601",
]


def _row(
    nome: str,
    matricula: str,
    ua: str,
    tipo: str,
    bruto: str,
    liquido: str,
    *,
    prev: str = "0,00",
    ir: str = "0,00",
    outros: str = "0,00",
    teto: str = "0,00",
) -> tuple[str, ...]:
    return (nome, matricula, ua, tipo, bruto, prev, ir, outros, teto, liquido)


# 202601 — NORMAL: bruto 3310,30; líquido 3105,10; 5 registros, 4 matrículas;
# duas linhas compartilham (00010003, UA/B, NORMAL) => chave múltipla; 1 líquido
# negativo. PREVNORMAL: 5000,00 (outro conjunto).
ROWS_202601 = [
    _row(NOME_A, "00010001", "UA/A", "NORMAL", "1000,10", "985,10", prev="10,00", ir="5,00"),
    _row(NOME_B, "00010002", "UA/A", "NORMAL", "2000,20", "1900,00"),
    _row(NOME_C, "00010003", "UA/B", "NORMAL", "100,00", "90,00"),
    _row(NOME_D, "00010003", "UA/B", "NORMAL", "200,00", "180,00"),
    _row(NOME_E, "00010004", "UA/C", "NORMAL", "10,00", "-50,00"),
    _row(NOME_F, "00010005", "UA/A", "PREVNORMAL", "5000,00", "4000,00"),
]

# 202602 — NORMAL: bruto 5000,00; PREVNORMAL: 2500,00.
ROWS_202602 = [
    _row(NOME_A, "00020001", "UA/A", "NORMAL", "4000,00", "3500,00"),
    _row(NOME_B, "00020002", "UA/B", "NORMAL", "1000,00", "900,00"),
    _row(NOME_G, "00020003", "UA/A", "PREVNORMAL", "2500,00", "2000,00"),
]

# 202603 — 100 registros NORMAL com bruto 1,00..100,00 (soma 5050,00).
# Percentis contínuos: p99=99,01 (só 100), p95=95,05 (96..100),
# p90=90,10 (91..100). Serve para conferir a participação populacional à mão.
ROWS_202603 = [
    _row(NOME_A, f"0003{i:04d}", "UA/A", "NORMAL", f"{i},00", f"{i},00") for i in range(1, 101)
]

# 202604 — 101 registros (1..101, soma 5151,00). p99 = 100,00 inclui dois
# registros (100 e 101), provando que maior_registro_pct < top1_pct.
ROWS_202604 = [
    _row(NOME_A, f"0004{i:04d}", "UA/A", "NORMAL", f"{i},00", f"{i},00") for i in range(1, 102)
]

COMPETENCIAS = (
    ("202601", ROWS_202601),
    ("202602", ROWS_202602),
    ("202603", ROWS_202603),
    ("202604", ROWS_202604),
)


def _write_csv(path: Path, rows: list[tuple[str, ...]]) -> Path:
    lines = [HEADER, *(";".join(row) for row in rows)]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))
    return path


def _criar_base(settings: Settings) -> None:
    settings.ensure_dirs()
    conn = sqlite3.connect(settings.db_path)
    conn.row_factory = sqlite3.Row
    try:
        registry.ensure_schema(conn)
        for competencia, rows in COMPETENCIAS:
            path = _write_csv(
                settings.raw_dir
                / competencia[:4]
                / competencia[4:]
                / f"ArquivoTC{competencia}.csv",
                rows,
            )
            url = f"https://exemplo.invalid/ArquivoTC{competencia}.csv"
            file_id = registry.upsert_file(conn, url=url, competencia=competencia)
            registry.mark_file_collected(
                conn,
                file_id,
                status="downloaded",
                path=path.relative_to(settings.data_dir).as_posix(),
                sha256=sha256_file(path),
                size_bytes=path.stat().st_size,
            )
        relatorio = build(
            [competencia for competencia, _ in COMPETENCIAS],
            settings=settings,
            conn=conn,
            use_lock=False,
        )
        assert [resultado.status for resultado in relatorio.results] == [
            "published",
            "published",
            "published",
            "published",
        ]
    finally:
        conn.close()


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    settings = Settings(data_dir=tmp_path / "data")
    _criar_base(settings)
    return TestClient(create_app(settings))


@pytest.fixture(autouse=True)
def _fechar_sessoes() -> None:
    yield
    reset_sessions()


def _chaves(obj) -> set[str]:
    encontradas: set[str] = set()
    if isinstance(obj, dict):
        for chave, valor in obj.items():
            encontradas.add(str(chave).lower())
            encontradas |= _chaves(valor)
    elif isinstance(obj, list):
        for valor in obj:
            encontradas |= _chaves(valor)
    return encontradas


def _asserir_envelope(corpo: dict, *, conjunto: tuple[str, int] | None) -> None:
    envelope = corpo["envelope"]
    assert set(envelope) == {
        "fontes",
        "competencias",
        "conjunto",
        "etl_run_ids",
        "gerado_em",
        "filtros",
        "limitacoes",
    }
    assert envelope["fontes"]
    assert all(nome.startswith("ArquivoTC") for nome in envelope["fontes"])
    assert envelope["competencias"] == sorted(envelope["competencias"])
    assert envelope["etl_run_ids"], "todo recorte deve apontar para ao menos um build"
    assert envelope["gerado_em"]
    assert isinstance(envelope["filtros"], dict)
    assert envelope["limitacoes"]
    if conjunto is None:
        assert envelope["conjunto"] is None
    else:
        assert envelope["conjunto"] == {"id": conjunto[0], "versao": conjunto[1]}
    assert corpo["avisos"] == []


# ------------------------------------------------------------------ 1) resumo
def test_resumo_contrato_e_precisao_decimal(client):
    resposta = client.get("/api/analytics/resumo?competencia=202601&conjunto=folha_mensal")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["competencia"] == "202601"
    assert corpo["registros"] == 5
    assert corpo["matriculas_distintas"] == 4
    # 1000,10 + 2000,20 + 100,00 + 200,00 + 10,00: float daria 3310.2999...
    assert corpo["soma_bruto"] == "3310.30"
    assert corpo["soma_liquido"] == "3105.10"
    assert corpo["media_bruta"] == "662.06"
    assert corpo["mediana_bruta"] == "200.00"
    assert corpo["p75_bruta"] == "1000.10"
    assert corpo["minimo_bruto"] == "10.00"
    assert corpo["maximo_bruto"] == "2000.20"
    assert corpo["registros_liquido_negativo"] == 1
    assert corpo["registros_chave_multipla"] == 2
    _asserir_envelope(corpo, conjunto=("folha_mensal", 1))


def test_resumo_conjunto_complementos_e_versao_explicita(client):
    complementos = client.get("/api/analytics/resumo?competencia=202601&conjunto=complementos@1")
    assert complementos.status_code == 200
    assert complementos.json()["registros"] == 1
    assert complementos.json()["soma_bruto"] == "5000.00"
    _asserir_envelope(complementos.json(), conjunto=("complementos", 1))


# ------------------------------------------------------------------ 2) série
def test_serie_monetaria_e_contagem(client):
    monetaria = client.get(
        "/api/analytics/serie?conjunto=folha_mensal&metrica=soma_bruto&de=202601&ate=202602"
    )
    assert monetaria.status_code == 200
    corpo = monetaria.json()
    assert corpo["metrica"] == "soma_bruto"
    assert corpo["pontos"] == [
        {"competencia": "202601", "valor": "3310.30"},
        {"competencia": "202602", "valor": "5000.00"},
    ]
    _asserir_envelope(corpo, conjunto=("folha_mensal", 1))

    contagem = client.get(
        "/api/analytics/serie?conjunto=folha_mensal&metrica=registros&de=202601&ate=202602"
    ).json()
    assert [ponto["valor"] for ponto in contagem["pontos"]] == [5, 2]
    assert all(isinstance(ponto["valor"], int) for ponto in contagem["pontos"])


def test_serie_mediana_pelo_duckdb(client):
    corpo = client.get(
        "/api/analytics/serie?conjunto=folha_mensal&metrica=mediana_bruta&de=202601&ate=202601"
    ).json()
    assert corpo["pontos"] == [{"competencia": "202601", "valor": "200.00"}]


# ------------------------------------------------------------ 3) distribuição
def test_distribuicao_faixas_padrao_e_percentis(client):
    resposta = client.get("/api/analytics/distribuicao?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()

    faixas = corpo["faixas"]
    assert [faixa["rotulo"] for faixa in faixas] == [
        "0-5000",
        "5000-10000",
        "10000-20000",
        "20000-50000",
        "50000+",
    ]
    assert [faixa["registros"] for faixa in faixas] == [5, 0, 0, 0, 0]
    assert faixas[0]["participacao"] == 1.0
    assert faixas[-1]["minimo"] == "50000.00"
    assert faixas[-1]["maximo"] is None
    assert set(corpo["percentis"]) == {"p10", "p25", "p50", "p75", "p90", "p95", "p99"}
    assert corpo["percentis"]["p50"] == "200.00"
    assert corpo["percentis"]["p75"] == "1000.10"
    _asserir_envelope(corpo, conjunto=("folha_mensal", 1))


def test_distribuicao_faixas_customizadas(client):
    corpo = client.get(
        "/api/analytics/distribuicao?competencia=202601&faixas=0-1000,1000%2B"
    ).json()
    assert [faixa["registros"] for faixa in corpo["faixas"]] == [3, 2]
    assert [faixa["minimo"] for faixa in corpo["faixas"]] == ["0.00", "1000.00"]
    assert corpo["faixas"][1]["maximo"] is None
    assert sum(faixa["participacao"] for faixa in corpo["faixas"]) == 1.0


@pytest.mark.parametrize("faixas", ["abc", "10-5", "0-", "-1+", "1-2-3", "1,2"])
def test_distribuicao_faixas_invalidas(client, faixas):
    resposta = client.get(f"/api/analytics/distribuicao?competencia=202601&faixas={faixas}")
    assert resposta.status_code == 422
    corpo = resposta.json()
    assert corpo["tipo"] == "parametro_invalido"
    assert corpo["campo"] == "faixas"
    assert corpo["correlation_id"]


# ---------------------------------------------------------------- 4) ranking
def test_ranking_ordenado_e_porta_detalhada(client):
    resposta = client.get("/api/analytics/ranking?competencia=202601&limite=3&ordem=bruto")
    assert resposta.status_code == 200
    corpo = resposta.json()
    itens = corpo["itens"]
    assert [item["posicao"] for item in itens] == [1, 2, 3]
    assert [item["valor_bruto"] for item in itens] == ["2000.20", "1000.10", "200.00"]
    assert itens[0]["nome"] == NOME_B
    assert itens[0]["matricula"] == "00010002"
    assert itens[0]["registros_na_chave"] == 1
    # As duas linhas da matrícula 00010003 aparecem separadas (chave preservada).
    assert itens[2]["matricula"] == "00010003"
    assert itens[2]["registros_na_chave"] == 2
    _asserir_envelope(corpo, conjunto=("folha_mensal", 1))


def test_ranking_ordem_crescente_e_limite(client):
    corpo = client.get(
        "/api/analytics/ranking?competencia=202601&limite=1&ordem=bruto_menor"
    ).json()
    assert len(corpo["itens"]) == 1
    assert corpo["itens"][0]["valor_bruto"] == "10.00"
    assert corpo["itens"][0]["valor_liquido"] == "-50.00"


# ----------------------------------------------------------- 5) concentração
def test_concentracao_monotonica_e_lorenz(client):
    resposta = client.get("/api/analytics/concentracao?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["base"] == "registros"
    assert corpo["rotulo_semantica"] == "participacao_populacional"
    assert corpo["n"] == corpo["n_registros_base"] == 5
    assert 0.0 <= corpo["gini"] <= 1.0
    assert corpo["top1_pct"] <= corpo["top5_pct"] <= corpo["top10_pct"]
    # Com 5 registros, p90/p95/p99 caem todos acima de 2000,20: só o maior entra.
    esperado = 2000.20 / 3310.30
    assert corpo["top1_pct"] == pytest.approx(esperado, abs=1e-6)
    assert corpo["top5_pct"] == pytest.approx(esperado, abs=1e-6)
    assert corpo["top10_pct"] == pytest.approx(esperado, abs=1e-6)
    assert corpo["n_registros_top1"] == 1
    assert corpo["n_registros_top5"] == 1
    assert corpo["n_registros_top10"] == 1
    # Métricas antigas, agora nomeadas sem ambiguidade.
    assert corpo["maior_registro_pct"] == pytest.approx(esperado, abs=1e-6)
    assert corpo["top5_registros_pct"] == 1.0  # os 5 maiores = todos
    assert corpo["top10_registros_pct"] == 1.0

    lorenz = corpo["lorenz"]
    assert len(lorenz) == 101
    assert lorenz[0] == {"fracao_populacao": 0.0, "fracao_renda": 0.0}
    assert lorenz[-1]["fracao_populacao"] == 1.0
    assert lorenz[-1]["fracao_renda"] == 1.0
    populacao = [ponto["fracao_populacao"] for ponto in lorenz]
    renda = [ponto["fracao_renda"] for ponto in lorenz]
    assert populacao == sorted(populacao)
    assert renda == sorted(renda)
    assert all(renda_inicio <= renda_fim for renda_inicio, renda_fim in pairwise(renda))
    # Limitação explícita: unidade é registro de pagamento, não pessoa.
    assert any(
        "registro de pagamento" in texto and "não pessoa" in texto
        for texto in corpo["envelope"]["limitacoes"]
    )
    _asserir_envelope(corpo, conjunto=("folha_mensal", 1))


def test_concentracao_participacao_populacional_100_registros(client):
    """Valores 1..100: p99 -> 100; p95 -> 96..100; p90 -> 91..100."""
    corpo = client.get("/api/analytics/concentracao?competencia=202603").json()
    total = 5050.0  # 1 + 2 + ... + 100

    assert corpo["base"] == "registros"
    assert corpo["rotulo_semantica"] == "participacao_populacional"
    assert corpo["n"] == corpo["n_registros_base"] == 100
    assert corpo["n_registros_top1"] == 1
    assert corpo["n_registros_top5"] == 5
    assert corpo["n_registros_top10"] == 10
    assert corpo["top1_pct"] == pytest.approx(100 / total, abs=1e-6)
    assert corpo["top5_pct"] == pytest.approx(490 / total, abs=1e-6)
    assert corpo["top10_pct"] == pytest.approx(955 / total, abs=1e-6)
    assert corpo["top1_pct"] <= corpo["top5_pct"] <= corpo["top10_pct"]
    assert all(0.0 <= corpo[chave] <= 1.0 for chave in ("top1_pct", "top5_pct", "top10_pct"))
    # Com 100 registros, top 1/5/10 registros coincidem numericamente com os
    # percentuais populacionais — mas são campos distintos e nomeados.
    assert corpo["maior_registro_pct"] == pytest.approx(100 / total, abs=1e-6)
    assert corpo["top5_registros_pct"] == pytest.approx(490 / total, abs=1e-6)
    assert corpo["top10_registros_pct"] == pytest.approx(955 / total, abs=1e-6)


def test_concentracao_registros_pagina_e_ordena_top10(client):
    resposta = client.get(
        "/api/analytics/concentracao/registros",
        params={
            "competencia": "202603",
            "conjunto": "folha_mensal@1",
            "recorte": "top10",
            "limite": 3,
            "offset": 2,
            "ordem": "nome",
        },
    )
    assert resposta.status_code == 200
    assert resposta.headers.get("cache-control") == "no-store"
    corpo = resposta.json()
    assert corpo["total"] == 10
    assert corpo["n_registros_base"] == 100
    assert corpo["limiar"] == "90.10"
    assert [item["posicao"] for item in corpo["itens"]] == [3, 4, 5]
    nomes = [item["nome"] for item in corpo["itens"]]
    assert nomes == sorted(nomes)
    assert all(item["valor_bruto"] >= "90.10" for item in corpo["itens"])

    ultima = client.get(
        "/api/analytics/concentracao/registros",
        params={
            "competencia": "202603",
            "recorte": "top10",
            "limite": 3,
            "offset": 9,
        },
    ).json()
    assert len(ultima["itens"]) == 1
    assert ultima["itens"][0]["posicao"] == 10


def test_maior_registro_nao_supera_participacao_populacional(client):
    """Com 101 registros, p99 inclui dois registros; a métrica antiga é menor."""
    corpo = client.get("/api/analytics/concentracao?competencia=202604").json()
    total = 5151.0  # 1 + 2 + ... + 101

    assert corpo["n_registros_base"] == 101
    assert corpo["n_registros_top1"] == 2
    assert corpo["maior_registro_pct"] == pytest.approx(101 / total, abs=1e-6)
    assert corpo["top1_pct"] == pytest.approx(201 / total, abs=1e-6)
    assert corpo["maior_registro_pct"] < corpo["top1_pct"]


# ------------------------------------------------------------ 6) composição
def test_composicao_todos_os_tipos_com_conjunto(client):
    resposta = client.get("/api/analytics/composicao?competencia=202601")
    assert resposta.status_code == 200
    corpo = resposta.json()

    tipos = {item["tipo_folha"]: item for item in corpo["tipos"]}
    assert set(tipos) == {"NORMAL", "PREVNORMAL"}
    assert tipos["NORMAL"]["registros"] == 5
    assert tipos["NORMAL"]["soma_bruto"] == "3310.30"
    assert tipos["NORMAL"]["conjunto_id"] == "folha_mensal"
    assert tipos["PREVNORMAL"]["soma_bruto"] == "5000.00"
    assert tipos["PREVNORMAL"]["conjunto_id"] == "complementos"
    assert sum(item["participacao"] for item in corpo["tipos"]) == pytest.approx(1.0)
    _asserir_envelope(corpo, conjunto=None)


# ------------------------------------------------------- 7) evolução por tipo
def test_evolucao_tipo_series_paralelas(client):
    resposta = client.get(
        "/api/analytics/evolucao-tipo?de=202601&ate=202602"
        "&tipos=NORMAL,PREVNORMAL&metrica=soma_bruto"
    )
    assert resposta.status_code == 200
    corpo = resposta.json()

    series = {serie["tipo_folha"]: serie["pontos"] for serie in corpo["series"]}
    assert series["NORMAL"] == [
        {"competencia": "202601", "valor": "3310.30"},
        {"competencia": "202602", "valor": "5000.00"},
    ]
    assert series["PREVNORMAL"] == [
        {"competencia": "202601", "valor": "5000.00"},
        {"competencia": "202602", "valor": "2500.00"},
    ]
    _asserir_envelope(corpo, conjunto=None)


def test_evolucao_tipo_limite_de_cinco_e_tipo_sem_dados(client):
    seis = client.get(
        "/api/analytics/evolucao-tipo?de=202601&ate=202602&tipos=NORMAL,PREVNORMAL,A,B,C,D"
    )
    assert seis.status_code == 422
    assert seis.json()["campo"] == "tipos"

    ausente = client.get(
        "/api/analytics/evolucao-tipo?de=202601&ate=202601&tipos=NORMAL,INEXISTENTE"
    )
    assert ausente.status_code == 200
    corpo = ausente.json()
    assert "tipo_sem_dados:INEXISTENTE" in corpo["avisos"]
    assert {serie["tipo_folha"] for serie in corpo["series"]} == {"NORMAL", "INEXISTENTE"}


# --------------------------------------------------------------- validações
def test_competencia_inexistente_404(client):
    resposta = client.get("/api/analytics/resumo?competencia=209912")
    assert resposta.status_code == 404
    corpo = resposta.json()
    assert corpo["tipo"] == "nao_encontrado"
    assert corpo["campo"] == "competencia"


@pytest.mark.parametrize(
    "url",
    [
        "/api/analytics/resumo?competencia=2026",
        "/api/analytics/resumo?competencia=202601&conjunto=Invalido!",
        "/api/analytics/ranking?competencia=202601&limite=0",
        "/api/analytics/ranking?competencia=202601&limite=501",
        "/api/analytics/ranking?competencia=202601&ordem=medio",
        "/api/analytics/serie?de=202601&ate=202602&metrica=desvio",
        "/api/analytics/evolucao-tipo?de=202601&ate=202602&tipos=NORMAL&metrica=gini",
    ],
)
def test_parametros_422(client, url):
    assert client.get(url).status_code == 422


def test_conjunto_desconhecido_404(client):
    desconhecido = client.get("/api/analytics/resumo?competencia=202601&conjunto=foo")
    assert desconhecido.status_code == 404
    assert desconhecido.json()["campo"] == "conjunto"

    versao = client.get("/api/analytics/resumo?competencia=202601&conjunto=folha_mensal@9")
    assert versao.status_code == 404


def test_periodo_invertido_422(client):
    resposta = client.get("/api/analytics/serie?de=202602&ate=202601")
    assert resposta.status_code == 422
    assert resposta.json()["tipo"] == "parametro_invalido"
    assert resposta.json()["campo"] == "de"


def test_periodo_com_competencia_inexistente_404(client):
    resposta = client.get("/api/analytics/serie?de=202601&ate=209912")
    assert resposta.status_code == 404
    assert resposta.json()["campo"] == "ate"


# --------------------------------------------------------------- privacidade
@pytest.mark.parametrize("rota", ROTAS_AGREGADAS)
def test_rotas_agregadas_nao_expoem_nome_nem_matricula(client, rota):
    resposta = client.get(rota)
    assert resposta.status_code == 200

    assert NOME_A not in resposta.text
    assert NOME_B not in resposta.text
    assert "00010001" not in resposta.text
    assert "00010003" not in resposta.text

    chaves = _chaves(resposta.json())
    assert "nome" not in chaves
    assert "matricula" not in chaves
    assert "cpf" not in chaves


def test_ranking_e_a_unica_porta_detalhada(client):
    corpo = client.get("/api/analytics/ranking?competencia=202601&limite=10").json()
    assert corpo["itens"]
    assert {"nome", "matricula", "valor_bruto"} <= set(corpo["itens"][0])
    assert any("PORTA DETALHADA" in texto for texto in corpo["envelope"]["limitacoes"])
