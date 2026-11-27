"""Configuração central da aplicação.

Todas as opções podem ser sobrescritas por variáveis de ambiente com o prefixo
``RIO_`` (ex.: ``RIO_DATA_DIR``, ``RIO_PORT``) ou por um arquivo ``.env`` na raiz.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

APP_NAME = "Rio Transparência"
APP_VERSION = "0.1.0"


class Settings(BaseSettings):
    """Configuração única da aplicação."""

    model_config = SettingsConfigDict(
        env_prefix="RIO_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = APP_NAME
    app_version: str = APP_VERSION
    host: str = "127.0.0.1"
    port: int = 8000
    log_level: str = "INFO"

    # Diretório-base de todos os dados locais (fora do Git).
    data_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[3] / "data"
    )
    db_name: str = "operacional.sqlite3"
    #: Limite de memória do DuckDB (ex.: "2GB"). Vazio = padrão da biblioteca.
    duckdb_memory: str = ""

    @property
    def raw_dir(self) -> Path:
        """CSVs oficiais imutáveis, organizados por <ano>/<mês>."""
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        """Camada tratada/normalizada."""
        return self.data_dir / "processed"

    @property
    def parquet_dir(self) -> Path:
        """Armazenamento analítico (Parquet consultado por DuckDB)."""
        return self.data_dir / "parquet"

    @property
    def staging_dir(self) -> Path:
        """Staging endereçado por conteúdo (``processed/staging``)."""
        return self.processed_dir / "staging"

    @property
    def fact_dir(self) -> Path:
        """Dataset ``fact_pagamento`` particionado por competência e run."""
        return self.parquet_dir / "fact_pagamento"

    @property
    def parquet_meta_dir(self) -> Path:
        """Ponteiros e conjuntos versionados (``parquet/_meta``)."""
        return self.parquet_dir / "_meta"

    @property
    def duckdb_tmp_dir(self) -> Path:
        """Spill do DuckDB dentro de ``data/`` (nunca no %TEMP% do sistema)."""
        return self.data_dir / "tmp" / "duckdb"

    @property
    def etl_lock_path(self) -> Path:
        """Lock único do ETL (``metadata/etl.lock``)."""
        return self.metadata_dir / "etl.lock"

    @property
    def metadata_dir(self) -> Path:
        """Catálogos, relatórios de inspeção e metadados da fonte."""
        return self.data_dir / "metadata"

    @property
    def logs_dir(self) -> Path:
        """Logs da aplicação e das rotinas de coleta/ETL."""
        return self.data_dir / "logs"

    @property
    def backups_dir(self) -> Path:
        """Backups do banco operacional e das bases tratadas."""
        return self.data_dir / "backups"

    @property
    def reports_dir(self) -> Path:
        """Relatórios e dossiês exportados."""
        return self.data_dir / "reports"

    @property
    def documents_dir(self) -> Path:
        """Documentos locais referenciados por investigações (metadados)."""
        return self.data_dir / "documents"

    @property
    def db_path(self) -> Path:
        """Banco operacional SQLite (metadados; nunca o armazenamento analítico)."""
        return self.data_dir / self.db_name

    def all_dirs(self) -> tuple[Path, ...]:
        """Todas as pastas de dados gerenciadas."""
        return (
            self.raw_dir,
            self.processed_dir,
            self.parquet_dir,
            self.metadata_dir,
            self.logs_dir,
            self.backups_dir,
            self.reports_dir,
            self.documents_dir,
            self.staging_dir,
            self.fact_dir,
            self.parquet_meta_dir,
            self.duckdb_tmp_dir,
        )

    def ensure_dirs(self) -> None:
        """Cria as pastas de dados se não existirem (idempotente)."""
        for directory in self.all_dirs():
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Instância única de configuração (cacheada)."""
    return Settings()
