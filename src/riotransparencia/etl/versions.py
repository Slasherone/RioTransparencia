"""Versões, schema canônico e conjuntos de folha versionados.

Decisões registradas aqui (não em ``docs/``, que é fora do escopo deste pacote):

- ``folha_mensal@1`` = somente ``TIPO_FOLHA = 'NORMAL'`` (D046, decisão do
  usuário). ``status='aprovado'``; portanto a definição é imutável e qualquer
  mudança exige ``folha_mensal@2``.
- ``complementos@1`` = todos os registros cujo ``TIPO_FOLHA`` **não** é
  ``'NORMAL'``. É uma partição por exclusão, não uma classificação semântica:
  não afirma que "PREVNORMAL" ou "SUPLEMENTO 18" sejam complementos por
  natureza — apenas garante que esses registros apareçam em um conjunto
  separado e nomeado junto de qualquer indicador (D026/D041/D046). O status é
  ``proposto`` porque a semântica de cada tipo não é documentada pela fonte.

Os conjuntos são gravados como JSON versionado em
``data/parquet/_meta/conjuntos/<id>@<versao>.json`` e entram no fingerprint de
build: mudá-los gera builds novos, porque o recorte passa a ser outro.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

ETL_VERSION = "1.0.0"
LAYOUT_VERSION = 1
STAGING_SCHEMA_VERSION = 1

#: Nomes das 10 colunas oficiais, na ordem da fonte (``ArquivoTC<YYYYMM>.csv``).
CANONICAL_COLUMNS: tuple[str, ...] = (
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
)

#: Colunas internas (staging) na ordem em que são lidas do CSV.
SOURCE_TO_STAGING: tuple[tuple[str, str], ...] = (
    ("NOME", "nome"),
    ("MATRICULA", "matricula_raw"),
    ("SIGLA_UA", "sigla_ua"),
    ("TIPO_FOLHA", "tipo_folha"),
    ("REMUNERAÇÃO BRUTA", "bruto_raw"),
    ("DESCONTOS DE PREVIDÊNCIA", "prev_raw"),
    ("DESCONTOS DE IR", "ir_raw"),
    ("OUTROS DESCONTOS", "outros_raw"),
    ("DESCONTOS EXCEDENTE DE TETO", "teto_raw"),
    ("REMUNERAÇÃO LÍQUIDA", "liquido_raw"),
)

#: Pares (coluna bruta, coluna tipada) dos 6 totais monetários.
MONEY_COLUMNS: tuple[tuple[str, str], ...] = (
    ("bruto_raw", "valor_bruto"),
    ("prev_raw", "desc_prev"),
    ("ir_raw", "desc_ir"),
    ("outros_raw", "outros_desc"),
    ("teto_raw", "desc_teto"),
    ("liquido_raw", "valor_liquido"),
)

#: Colunas que aceitam valor negativo **medido na fonte**.
#:
#: A documentação da Fase 1 afirma "sem negativos" em 100% das linhas; a
#: varredura das 70 competências (17.304.627 linhas, 2026-11-26) mostra
#: 10.349 linhas com ``REMUNERAÇÃO LÍQUIDA`` negativa (``^-\\d+,\\d{2}$``,
#: ~0,06%) e nenhuma negativa nas outras 5 colunas monetárias. A exceção é
#: explícita e restrita a ``liquido_raw``: qualquer valor fora de
#: ``^-?\\d+,\\d{2}$`` (ou fora de ``^\\d+,\\d{2}$`` nas demais colunas) falha a
#: competência. Nenhum valor é corrigido; o negativo é preservado e marcado.
MONEY_COLUMNS_ALLOW_NEGATIVE: frozenset[str] = frozenset({"liquido_raw"})

KEY_COLUMNS: tuple[str, ...] = ("matricula", "sigla_ua", "tipo_folha")

#: Chave de duplicidade exata: os 10 campos de origem, texto bruto.
DUP_KEY_COLUMNS: tuple[str, ...] = (
    "nome",
    "matricula_raw",
    "sigla_ua",
    "tipo_folha",
    "bruto_raw",
    "prev_raw",
    "ir_raw",
    "outros_raw",
    "teto_raw",
    "liquido_raw",
)

FOLHA_MENSAL: dict[str, Any] = {
    "id": "folha_mensal",
    "versao": 1,
    "status": "aprovado",
    "modo_agregacao": "soma_de_pagamentos",
    "modo_membership": "inclusao",
    "tipos_incluidos": ["NORMAL"],
    "tipos_excluidos": [],
    "sobreposicao_declarada": False,
    "nivel_uso": ["institucional", "individual"],
    "justificativa": (
        "Decisão do usuário (D046): a folha mensal é composta apenas por "
        "TIPO_FOLHA='NORMAL'. A fonte não publica dicionário de tipos (D041); "
        "qualquer ampliação exige folha_mensal@2."
    ),
    "evidencia": [{"tipo": "analise_local", "ref": "docs/DECISION_LOG.md D046"}],
    "substitui": None,
}

COMPLEMENTOS: dict[str, Any] = {
    "id": "complementos",
    "versao": 1,
    "status": "proposto",
    "modo_agregacao": "soma_de_pagamentos",
    "modo_membership": "exclusao",
    "tipos_incluidos": [],
    "tipos_excluidos": ["NORMAL"],
    "sobreposicao_declarada": False,
    "nivel_uso": ["diagnostico"],
    "justificativa": (
        "Partição por exclusão: complementos são todos os registros cujo "
        "TIPO_FOLHA não é 'NORMAL' (PREVNORMAL, SUPLEMENTO 18, 13º, férias, "
        "rescisão e demais valores do domínio aberto). Não é classificação "
        "semântica de cada tipo, que a fonte não documenta (D041)."
    ),
    "evidencia": [{"tipo": "analise_local", "ref": "docs/DECISION_LOG.md D026/D041/D046"}],
    "substitui": None,
}

CONJUNTOS: tuple[dict[str, Any], ...] = (FOLHA_MENSAL, COMPLEMENTOS)

#: Identificador estável de versão dos conjuntos, usado no fingerprint.
CONJUNTOS_VERSION: str = "+".join(f"{c['id']}@{c['versao']}" for c in CONJUNTOS)


def conjunto_filename(conjunto: dict[str, Any]) -> str:
    """Nome do arquivo versionado do conjunto (ex.: ``folha_mensal@1.json``)."""
    return f"{conjunto['id']}@{conjunto['versao']}.json"


def conjuntos_fingerprint() -> str:
    """SHA-256 do conteúdo canônico dos conjuntos versionados."""
    canonical = json.dumps(
        [dict(sorted(c.items())) for c in CONJUNTOS],
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "CANONICAL_COLUMNS",
    "COMPLEMENTOS",
    "CONJUNTOS",
    "CONJUNTOS_VERSION",
    "DUP_KEY_COLUMNS",
    "ETL_VERSION",
    "FOLHA_MENSAL",
    "KEY_COLUMNS",
    "LAYOUT_VERSION",
    "MONEY_COLUMNS",
    "MONEY_COLUMNS_ALLOW_NEGATIVE",
    "SOURCE_TO_STAGING",
    "STAGING_SCHEMA_VERSION",
    "conjunto_filename",
    "conjuntos_fingerprint",
]
