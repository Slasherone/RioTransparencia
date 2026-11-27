"""Schema SQLite do monitoramento e da Central de Inteligência (Fase 7).

Tabelas operacionais: favoritos, regras de alerta versionadas e alertas
gerados. A Central é calculada sob demanda a partir de analytics + alertas;
não armazena conclusões.
"""

from __future__ import annotations

STATUS_ALERTA = ("novo", "lido", "arquivado")
SEVERIDADES = ("info", "atencao", "alta")

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS favoritos (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        tipo        TEXT NOT NULL,
        alvo        TEXT NOT NULL,
        rotulo      TEXT,
        created_at  TEXT NOT NULL,
        UNIQUE(tipo, alvo)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS regras_alerta (
        chave       TEXT PRIMARY KEY,
        nome        TEXT NOT NULL,
        descricao   TEXT,
        ativo       INTEGER NOT NULL DEFAULT 1,
        parametros  TEXT NOT NULL,
        versao      INTEGER NOT NULL DEFAULT 1,
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS regras_alerta_historico (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        chave       TEXT NOT NULL,
        versao      INTEGER NOT NULL,
        ativo       INTEGER NOT NULL,
        parametros  TEXT NOT NULL,
        created_at  TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS alertas (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        regra_chave      TEXT NOT NULL,
        regra_versao     INTEGER NOT NULL,
        tipo             TEXT NOT NULL,
        competencia      TEXT,
        alvo             TEXT,
        titulo           TEXT NOT NULL,
        detalhe          TEXT,
        criterio         TEXT,
        valor_observado  TEXT,
        referencia       TEXT,
        severidade       TEXT NOT NULL DEFAULT 'info',
        status           TEXT NOT NULL DEFAULT 'novo',
        created_at       TEXT NOT NULL,
        updated_at       TEXT NOT NULL,
        UNIQUE(regra_chave, competencia, alvo)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_alertas_status ON alertas(status)",
    "CREATE INDEX IF NOT EXISTS idx_alertas_competencia ON alertas(competencia)",
    "CREATE INDEX IF NOT EXISTS idx_favoritos_tipo ON favoritos(tipo)",
)

REGRAS_PADRAO = (
    {
        "chave": "variacao_orgao",
        "nome": "Variação institucional por órgão",
        "descricao": "Compara a soma bruta de cada órgão com a competência anterior.",
        "parametros": {"limiar_pct": "10", "min_registros": 100},
        "ativo": 1,
    },
    {
        "chave": "falha_coleta",
        "nome": "Falha de coleta",
        "descricao": "Tentativas de download com erro na janela recente.",
        "parametros": {"janela_dias": 7},
        "ativo": 1,
    },
    {
        "chave": "falha_etl",
        "nome": "Falha de ETL",
        "descricao": "Competências com status de ETL diferente de publicado/inalterado.",
        "parametros": {"janela_dias": 7},
        "ativo": 1,
    },
    {
        "chave": "qualidade_integridade",
        "nome": "Qualidade/integridade da competência",
        "descricao": "Competências com inspeção ausente ou integrity_ok=false.",
        "parametros": {},
        "ativo": 1,
    },
)

__all__ = ["REGRAS_PADRAO", "SEVERIDADES", "STATUS_ALERTA", "_DDL"]
