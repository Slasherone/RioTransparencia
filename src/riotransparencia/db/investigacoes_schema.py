"""Schema SQLite do módulo de investigações (Fase 7).

As tabelas são operacionais e **não** armazenam dados da folha: guardam o
trabalho humano (título, observações, conclusões), referências de evidência
(competência, SHA-256 do arquivo, linha) e metadados de documentos. Nenhum
registro de pagamento é copiado para cá.

O schema é criado de forma idempotente no primeiro uso do módulo e também está
em ``db/bootstrap.py`` para migração explícita. Não há exclusão automática de
investigações; arquivamento é um status.
"""

from __future__ import annotations

STATUS_INVESTIGACAO = (
    "nova",
    "em_analise",
    "aguardando_documentacao",
    "aguardando_validacao",
    "concluida",
    "arquivada",
)

PRIORIDADES = ("baixa", "media", "alta", "critica")

STATUS_REVALIDACAO = ("ok", "alterado", "ausente", "sem_referencia")

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS investigacoes (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        titulo       TEXT NOT NULL,
        assunto      TEXT NOT NULL DEFAULT '',
        categoria    TEXT NOT NULL,
        prioridade   TEXT NOT NULL,
        status       TEXT NOT NULL,
        responsavel  TEXT,
        observacoes  TEXT,
        conclusoes   TEXT,
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL,
        archived_at  TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS investigacao_historico (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        investigacao_id  INTEGER NOT NULL
                         REFERENCES investigacoes(id) ON DELETE CASCADE,
        campo            TEXT NOT NULL,
        valor_anterior   TEXT,
        valor_novo       TEXT,
        autor            TEXT,
        detalhe          TEXT,
        created_at       TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS investigacao_comentarios (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        investigacao_id  INTEGER NOT NULL
                         REFERENCES investigacoes(id) ON DELETE CASCADE,
        autor            TEXT,
        texto            TEXT NOT NULL,
        created_at       TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS investigacao_evidencias (
        id                   INTEGER PRIMARY KEY AUTOINCREMENT,
        investigacao_id      INTEGER NOT NULL
                             REFERENCES investigacoes(id) ON DELETE CASCADE,
        titulo               TEXT NOT NULL,
        competencia          TEXT,
        arquivo_sha256       TEXT,
        source_line          INTEGER,
        etl_run_id           TEXT,
        criterio             TEXT,
        resultado            TEXT,
        valor_observado      TEXT,
        coletado_em          TEXT,
        base_versao          TEXT,
        revalidado_em        TEXT,
        revalidado_sha256    TEXT,
        created_at           TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS investigacao_documentos (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        investigacao_id  INTEGER NOT NULL
                         REFERENCES investigacoes(id) ON DELETE CASCADE,
        titulo           TEXT NOT NULL,
        caminho          TEXT NOT NULL,
        sha256           TEXT,
        descricao        TEXT,
        created_at       TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_investigacoes_status ON investigacoes(status)",
    "CREATE INDEX IF NOT EXISTS idx_investigacoes_updated ON investigacoes(updated_at)",
    (
        "CREATE INDEX IF NOT EXISTS idx_evidencias_investigacao "
        "ON investigacao_evidencias(investigacao_id)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_comentarios_investigacao "
        "ON investigacao_comentarios(investigacao_id)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_documentos_investigacao "
        "ON investigacao_documentos(investigacao_id)"
    ),
)

__all__ = [
    "PRIORIDADES",
    "STATUS_INVESTIGACAO",
    "STATUS_REVALIDACAO",
    "_DDL",
]
