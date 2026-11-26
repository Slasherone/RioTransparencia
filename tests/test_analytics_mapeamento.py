"""Testes do mapeamento `SIGLA_UA` → órgão/área (D053)."""

from __future__ import annotations

from riotransparencia.analytics.mapeamento import (
    MAPEAMENTO_VERSION,
    mapear,
    prefixo_de,
)


def test_prefixo_usa_primeiro_token():
    assert prefixo_de("RS/PRE/NG-HMRG") == "RS"
    assert prefixo_de("  GM/IG/DRH ") == "GM"
    assert prefixo_de("COMLURB") == "COMLURB"
    assert prefixo_de("") == ""
    assert prefixo_de(None) == ""


def test_secretaria_nomeada_no_proprio_prefixo():
    m = mapear("SMS")
    assert m.mapeado is True
    assert m.orgao.area == "Saúde"
    assert m.orgao.confianca == "alta"
    assert m.orgao.inferida is False


def test_riosauide_e_saude_alta():
    m = mapear("RS/PRE/NG-HMRG")
    assert m.orgao_id == "RIOSAUDE"
    assert m.area == "Saúde"
    assert m.orgao.inferida is False


def test_guarda_municipal_alta():
    m = mapear("GM/IG/DRH/CAP/GPE/SCF")
    assert m.orgao_id == "GMRIO"
    assert m.area == "Administração"


def test_funprevi_nomeia_o_orgao_no_rotulo():
    m = mapear("FUNPREVI (SME)")
    assert m.mapeado is True
    assert m.orgao_id == "SME"
    assert m.area == "Educação"
    assert m.orgao.confianca == "alta"

    m = mapear("FUNPREVI (SMS)")
    assert m.orgao_id == "SMS"
    assert m.area == "Saúde"


def test_funprevi_com_sigla_desconhecida_nao_e_mapeado_como_fato():
    m = mapear("FUNPREVI (XPTO)")
    assert m.mapeado is False
    assert m.area == "Não classificado"
    assert m.orgao.confianca == "baixa"


def test_rede_escolar_e_inferencia_sinalizada():
    m = mapear("E/10.10.001")
    assert m.mapeado is True
    assert m.area == "Educação"
    assert m.orgao.inferida is True
    assert m.orgao.confianca == "baixa"


def test_rede_de_saude_e_inferencia_sinalizada():
    m = mapear("S/SUBHUE/CGE-1/HMSA/CM/DE")
    assert m.mapeado is True
    assert m.area == "Saúde"
    assert m.orgao.inferida is True


def test_prefixo_sem_evidencia_nao_e_mapeado():
    for prefixo in ("AS", "SC", "CVL", "ZZZ"):
        m = mapear(prefixo)
        assert m.mapeado is False, prefixo
        assert m.area == "Não classificado"
        assert m.orgao_id == "NAO-MAPEADO"


def test_sigla_do_csv_diferente_da_oficial_tem_confianca_media():
    assert mapear("FP").orgao_id == "FPJ"
    assert mapear("FP").orgao.confianca == "media"
    assert mapear("PG").orgao_id == "PGM"
    assert mapear("PG").orgao.confianca == "media"


def test_versao_do_mapeamento_declarada():
    assert MAPEAMENTO_VERSION == "1"
