"""Funções puras e tabelas versionadas da camada analítica.

Este pacote **não faz I/O**: não conhece caminho de arquivo, DuckDB ou SQL
(D018). As funções recebem valores já materializados e devolvem resultados
calculados; a API é quem consulta as views e passa os valores adiante.

Módulos:

- :mod:`riotransparencia.analytics.teto` — tabela de vigência do subsídio do
  Prefeito (limite municipal, CF art. 37, XI, redação da EC 41/2003);
- :mod:`riotransparencia.analytics.anomalias` — IQR e z-score como funções
  puras sobre uma sequência de valores.
"""

from __future__ import annotations

from riotransparencia.analytics.anomalias import (
    AnomaliaResumo,
    iqr,
    quantile_linear,
    zscore,
)
from riotransparencia.analytics.teto import (
    TABELA_ID,
    TABELA_VERSAO,
    VIGENCIAS,
    TetoVigente,
    VigenciaTeto,
    teto_para,
)

__all__ = [
    "TABELA_ID",
    "TABELA_VERSAO",
    "VIGENCIAS",
    "AnomaliaResumo",
    "TetoVigente",
    "VigenciaTeto",
    "iqr",
    "quantile_linear",
    "teto_para",
    "zscore",
]
