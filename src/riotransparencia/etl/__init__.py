"""ETL local da folha: staging, validação, fato Parquet e views DuckDB.

Este pacote implementa o recorte da Fase 3 descrito em ``docs/ARCHITECTURE.md``
§4/§9 e ``docs/DATA_MODEL.md`` §10–14. Regras estruturais que valem para todo o
pacote:

- **Uma linha de origem = uma linha no staging = uma linha no fato.** Nenhuma
  linha é descartada, corrigida ou consolidada na carga. Duplicidade exata e
  multiplicidade de chave viram colunas de diagnóstico.
- **Fail-closed por competência.** Violação de invariante (schema, contagem de
  linhas, hash do arquivo, nulos em campo obrigatório, valor monetário fora do
  padrão) impede a publicação *daquela* competência; as demais seguem.
- **Nada é sobrescrito.** Builds vivem em ``run=<etl_run_id>`` endereçado por
  conteúdo; o que muda entre execuções é o ponteiro ``_meta/competencia``,
  substituído atomicamente.
- **Privacidade.** Logs, relatórios e manifestos contêm apenas agregados
  (contagens, taxas, somas por tipo de folha) e identificadores técnicos
  (competência, SHA-256, ``source_line``). Nunca nome, matrícula ou valor de
  uma linha.
"""

from __future__ import annotations

from riotransparencia.etl.versions import (
    CANONICAL_COLUMNS,
    ETL_VERSION,
    LAYOUT_VERSION,
    STAGING_SCHEMA_VERSION,
)

__all__ = [
    "CANONICAL_COLUMNS",
    "ETL_VERSION",
    "LAYOUT_VERSION",
    "STAGING_SCHEMA_VERSION",
]
