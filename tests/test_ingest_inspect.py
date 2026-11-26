"""Testes da inspeção de CSV — fixtures sintéticos (cp1252/utf-8), sem dados reais."""

import json

import pytest

from riotransparencia.ingest.inspect_csv import (
    InspectError,
    compare_inspections,
    detect_delimiter,
    detect_encoding,
    inspect_csv,
    save_comparison,
    save_inspection,
)

# CSV sintético A: cp1252, ";", CRLF — 4 linhas, 1 par duplicado exato,
# campos vazios, dinheiro no formato BR, coluna de competência única.
LINHAS_A = [
    "NOME_TESTE;MATRICULA;MES_ANO;BRUTO;OBS",
    "PESSOA EXEMPLO UM;100001;11/2021;1.234,56;",
    "PESSOA EXEMPLO DOIS;100002;11/2021;2.345,67;OBSERVAÇÃO ÇÃ",
    "PESSOA EXEMPLO UM;100001;11/2021;1.234,56;",
    "PESSOA EXEMPLO TRES;;11/2021;0,00;x",
]

# CSV sintético B: schema diferente (sem OBS, com CARGO_EX; MATRICULA textual)
LINHAS_B = [
    "NOME_TESTE;MATRICULA;MES_ANO;BRUTO;CARGO_EX",
    "PESSOA EXEMPLO UM;100001-A;11/2022;1.234,56;CARGO EXEMPLO X",
    "PESSOA EXEMPLO QUATRO;100004;11/2022;999,99;CARGO EXEMPLO Y",
]


def _escrever(path, linhas, encoding="cp1252", eol="\r\n"):
    path.write_bytes(eol.join(linhas).encode(encoding) + eol.encode(encoding))
    return path


@pytest.fixture()
def csv_a(tmp_path):
    return _escrever(tmp_path / "ArquivoTC202111.csv", LINHAS_A)


@pytest.fixture()
def csv_b(tmp_path):
    return _escrever(tmp_path / "ArquivoTC202211.csv", LINHAS_B)


def test_detect_encoding_cp1252(csv_a):
    encoding, method = detect_encoding(csv_a)
    assert encoding == "cp1252"
    assert method == "strict-decode"


def test_detect_encoding_utf8_e_bom(tmp_path):
    simples = tmp_path / "u.csv"
    simples.write_bytes(b"A;B\n1;x\n")
    assert detect_encoding(simples) == ("utf-8", "strict-decode")

    com_bom = tmp_path / "bom.csv"
    com_bom.write_bytes(b"\xef\xbb\xbf" + b"A;B\n1;x\n")
    assert detect_encoding(com_bom) == ("utf-8-sig", "bom")


def test_detect_encoding_arquivo_vazio(tmp_path):
    vazio = tmp_path / "vazio.csv"
    vazio.write_bytes(b"")
    with pytest.raises(InspectError):
        detect_encoding(vazio)


def test_detect_delimiter(tmp_path):
    ponto_virgula = tmp_path / "pv.csv"
    ponto_virgula.write_bytes(b"A;B;C\n")
    assert detect_delimiter(ponto_virgula, "utf-8") == ";"

    virgula = tmp_path / "v.csv"
    virgula.write_bytes(b"A,B,C\n")
    assert detect_delimiter(virgula, "utf-8") == ","


def test_inspect_csv_a_formato_e_contagens(csv_a, tmp_path):
    payload = inspect_csv(csv_a, competencia="202111", tmp_dir=tmp_path)

    fmt = payload["format"]
    assert fmt["encoding"] == "cp1252"
    assert fmt["delimiter"] == ";"
    assert fmt["line_terminator"] == "CRLF"
    assert fmt["has_header"] is True
    assert payload["rows"] == 4
    assert [c["name"] for c in payload["columns"]] == [
        "NOME_TESTE", "MATRICULA", "MES_ANO", "BRUTO", "OBS",
    ]
    assert payload["strict_inference_ok"] is True


def test_inspect_csv_a_colunas(csv_a, tmp_path):
    payload = inspect_csv(csv_a, competencia="202111", tmp_dir=tmp_path)
    cols = {c["name"]: c for c in payload["columns"]}

    matricula = cols["MATRICULA"]
    assert matricula["inferred_type"] == "Int64"
    assert matricula["missing_count"] == 1  # linha 4 sem matrícula
    assert matricula["empty_string_count"] == 1
    assert matricula["unique_count"] == 3  # "", 100001, 100002
    assert matricula["patterns"]["integer"] == 1.0
    assert matricula["numeric_min"] == 100001
    assert matricula["numeric_max"] == 100002

    bruto = cols["BRUTO"]
    assert bruto["inferred_type"] == "String"  # decimal BR não é numérico p/ Polars
    assert bruto["patterns"]["decimal_br"] == 1.0
    assert bruto["missing_count"] == 0

    obs = cols["OBS"]
    assert obs["empty_string_count"] == 2
    assert obs["missing_count"] == 2
    assert obs["unique_count"] == 3  # "", texto, "x"


def test_inspect_csv_a_duplicidades_e_competencia(csv_a, tmp_path):
    payload = inspect_csv(csv_a, competencia="202111", tmp_dir=tmp_path)

    dups = payload["duplicates"]
    assert dups == {"rows_involved": 2, "groups": 1, "redundant_rows": 1}

    comp_cols = payload["competencia_columns"]
    assert [c["name"] for c in comp_cols] == ["MES_ANO"]
    mes_ano = comp_cols[0]
    assert mes_ano["unique_count"] == 1
    assert mes_ano["distinct_values"] == ["11/2021"]
    assert mes_ano["matches_file_competencia"] is True

    # competência divergente deve ser sinalizada
    payload2 = inspect_csv(csv_a, competencia="202112", tmp_dir=tmp_path)
    assert payload2["competencia_columns"][0]["matches_file_competencia"] is False


def test_inspect_csv_utf8_sem_transcode(tmp_path):
    arquivo = tmp_path / "utf8.csv"
    arquivo.write_bytes(b"A;B\n1;x\n2;y\n")
    payload = inspect_csv(arquivo, tmp_dir=tmp_path)
    assert payload["format"]["encoding"] == "utf-8"
    assert payload["rows"] == 2
    # nenhum arquivo temporário deve permanecer
    assert list(tmp_path.glob(".inspect_*")) == []


def test_inspect_arquivo_inexistente(tmp_path):
    with pytest.raises(InspectError):
        inspect_csv(tmp_path / "nao_existe.csv")


def test_save_inspection_nome_por_competencia(csv_a, tmp_path):
    payload = inspect_csv(csv_a, competencia="202111", tmp_dir=tmp_path)
    metadata = tmp_path / "metadata"
    out = save_inspection(payload, metadata)
    assert out.name == "inspection_202111.json"
    with out.open(encoding="utf-8") as fh:
        recarregado = json.load(fh)
    assert recarregado["rows"] == 4
    assert recarregado["file"]["sha256"] == payload["file"]["sha256"]


def test_inspect_aspas_soltas_nao_engolem_linhas(tmp_path):
    """Regressão: aspas duplas soltas no texto não podem ativar o quoting do parser.

    Os arquivos reais têm 2 linhas com uma aspa solta cada; com o quoting padrão
    do Polars a aspa abre uma região citada e dezenas de milhares de linhas
    desaparecem. A leitura deve ser feita com quote_char=None.
    """
    linhas = ["NOME;MATRICULA;TIPO_FOLHA;BRUTO"]
    for i in range(1, 51):
        nome = "PESSOA EXEMPLO"
        if i == 10:
            nome = 'PESSOA "APELIDO" EXEMPLO'
        if i == 30:
            nome = 'PESSOA COM ASPA SOLTA " EXEMPLO'
        linhas.append(f"{nome};{100000 + i};NORMAL;1.000,00")
    arquivo = _escrever(tmp_path / "aspas.csv", linhas)

    payload = inspect_csv(arquivo, tmp_dir=tmp_path)

    assert payload["rows"] == 50
    assert payload["structure"]["double_quote_chars"] == 3
    assert payload["structure"]["double_quote_lines"] == 2
    assert payload["structure"]["field_count_distribution"] == {"4": 51}
    assert payload["format"]["quoting"] == "none"
    assert payload["rows_expected"] == 50
    assert payload["integrity_ok"] is True
    # a coluna textual permanece texto, com os 3 valores distintos esperados
    assert payload["columns"][0]["inferred_type"] == "String"
    assert payload["columns"][0]["unique_count"] == 3


def test_inspect_linhas_malformadas_sinalizam_integridade(tmp_path):
    """Linha com campos a mais não pode ser truncada em silêncio."""
    linhas = [
        "A;B;C",
        "1;2;3",
        "4;5;6;7",  # campo extra
        "8;9;10",
    ]
    arquivo = _escrever(tmp_path / "ragged.csv", linhas)
    payload = inspect_csv(arquivo, tmp_dir=tmp_path)

    assert payload["structure"]["ragged"] is True
    assert payload["structure"]["distinct_field_counts"] == 2
    assert payload["integrity_ok"] is False
    assert payload["truncate_ragged_lines_used"] is True
    assert any("INTEGRIDADE" in nota for nota in payload["notes"])


def test_scan_structure_conta_linhas_fisicas(csv_a):
    from riotransparencia.ingest.inspect_csv import scan_structure

    estrutura = scan_structure(csv_a, ";")
    assert estrutura["physical_lines"] == 5  # cabeçalho + 4 linhas
    assert estrutura["blank_lines"] == 0
    assert estrutura["field_count_distribution"] == {"5": 5}
    assert estrutura["ragged"] is False
    assert estrutura["double_quote_chars"] == 0


def test_compare_inspections(csv_a, csv_b, tmp_path):
    payload_a = inspect_csv(csv_a, competencia="202111", tmp_dir=tmp_path)
    payload_b = inspect_csv(csv_b, competencia="202211", tmp_dir=tmp_path)
    comparison = compare_inspections(payload_a, payload_b)

    assert comparison["columns_only_in_a"] == ["OBS"]
    assert comparison["columns_only_in_b"] == ["CARGO_EX"]
    assert comparison["common_columns"] == ["BRUTO", "MATRICULA", "MES_ANO", "NOME_TESTE"]
    dtype_changes = {d["column"]: d for d in comparison["dtype_changes"]}
    assert "MATRICULA" in dtype_changes
    assert dtype_changes["MATRICULA"]["a"] == "Int64"
    assert dtype_changes["MATRICULA"]["b"] == "String"
    assert comparison["row_counts"] == {"a": 4, "b": 2}

    out = save_comparison(comparison, tmp_path / "metadata")
    assert out.name == "inspection_compare_202111_vs_202211.json"
    assert json.loads(out.read_text(encoding="utf-8"))["competencia_a"] == "202111"
