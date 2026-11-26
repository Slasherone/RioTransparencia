"""Erros tipados do ETL.

As mensagens carregam apenas metadados (competência, linha física, contagem de
colunas, taxa). Nenhuma mensagem interpola valor de célula, nome ou matrícula:
os erros viram log, coluna do SQLite e relatório.
"""

from __future__ import annotations


class EtlError(RuntimeError):
    """Erro base do ETL."""


class SourceError(EtlError):
    """Arquivo bruto ausente, ilegível ou não registrado no SQLite."""


class StagingError(EtlError):
    """Invariante de leitura/tipagem violado: a competência não é publicada.

    ``detalhes`` é um dicionário de agregados (ex.: contagem por coluna), nunca
    valores de linha.
    """

    def __init__(self, message: str, *, detalhes: dict | None = None) -> None:
        super().__init__(message)
        self.detalhes = detalhes or {}


class ValidationError(EtlError):
    """Invariante do fato violado depois da escrita: não publica."""

    def __init__(self, message: str, *, relatorio: dict | None = None) -> None:
        super().__init__(message)
        self.relatorio = relatorio or {}


class PublishError(EtlError):
    """Falha ao gravar manifesto/ponteiro ou registrar no SQLite."""


class LockError(EtlError):
    """Já existe um ETL em execução (``data/metadata/etl.lock``)."""


__all__ = [
    "EtlError",
    "LockError",
    "PublishError",
    "SourceError",
    "StagingError",
    "ValidationError",
]
