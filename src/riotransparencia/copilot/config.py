"""Rio Copilot — configuração local e segura.

O Copilot é **opcional e desligado por padrão**. A configuração é gravada no
SQLite operacional (tabela ``configuracoes``, chave ``copilot_config``), com
versão incrementada a cada alteração. A chave de API, quando usada, fica apenas
no banco local e nunca é devolvida pela API.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field

from riotransparencia.api.errors import ParametroInvalido, ServicoIndisponivel
from riotransparencia.core.config import Settings
from riotransparencia.db.bootstrap import CONFIGURACOES_DDL, get_conn

logger = logging.getLogger(__name__)

CHAVE_COPILOT = "copilot_config"
HOSTS_LOCAIS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}


class CopilotConfig(BaseModel):
    """Configuração efetiva do Copilot (inclui segredo apenas no armazenamento)."""

    model_config = ConfigDict(extra="forbid")

    ativo: bool = False
    base_url: str = Field(default="http://127.0.0.1:11434/v1", max_length=500)
    modelo: str = Field(default="llama3.2", max_length=200)
    api_key: str | None = Field(default=None, max_length=500)
    timeout_s: int = Field(default=60, ge=5, le=180)
    temperatura: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=800, ge=64, le=4096)
    max_iteracoes: int = Field(default=4, ge=1, le=8)
    permitir_remoto: bool = False


class CopilotConfigPublic(BaseModel):
    """Configuração devolvida pela API, sem o segredo."""

    model_config = ConfigDict(extra="forbid")

    ativo: bool
    base_url: str
    modelo: str
    timeout_s: int
    temperatura: float
    max_tokens: int
    max_iteracoes: int
    permitir_remoto: bool
    api_key_configurada: bool
    endpoint_local: bool
    versao: int
    updated_at: str | None = None


def _host_local(base_url: str) -> bool:
    try:
        host = urlparse(base_url).hostname
    except ValueError:
        return False
    return bool(host) and host.lower() in HOSTS_LOCAIS


def validar_config(config: CopilotConfig) -> CopilotConfig:
    """Valida URL, modelo e limites; bloqueia endpoint remoto por padrão."""
    url = config.base_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ParametroInvalido(
            "base_url deve ser uma URL http(s) válida, por exemplo "
            "http://127.0.0.1:11434/v1.",
            campo="base_url",
        )
    if not _host_local(url) and not config.permitir_remoto:
        raise ParametroInvalido(
            "por privacidade, o endpoint deve ser local (127.0.0.1, localhost ou "
            "::1). Para usar um endpoint remoto, marque permitir_remoto de forma "
            "explícita.",
            campo="base_url",
        )
    modelo = config.modelo.strip()
    if not modelo:
        raise ParametroInvalido("modelo não pode ser vazio.", campo="modelo")
    if config.max_iteracoes > 8:
        raise ParametroInvalido("max_iteracoes deve ser no máximo 8.", campo="max_iteracoes")
    return config.model_copy(
        update={
            "base_url": url.rstrip("/"),
            "modelo": modelo,
            "api_key": (config.api_key or "").strip() or None,
        }
    )


def _padrao() -> CopilotConfigPublic:
    config = CopilotConfig()
    return _publico(config, versao=0, updated_at=None)


def _publico(
    config: CopilotConfig, *, versao: int, updated_at: str | None
) -> CopilotConfigPublic:
    return CopilotConfigPublic(
        ativo=config.ativo,
        base_url=config.base_url,
        modelo=config.modelo,
        timeout_s=config.timeout_s,
        temperatura=config.temperatura,
        max_tokens=config.max_tokens,
        max_iteracoes=config.max_iteracoes,
        permitir_remoto=config.permitir_remoto,
        api_key_configurada=bool(config.api_key),
        endpoint_local=_host_local(config.base_url),
        versao=versao,
        updated_at=updated_at,
    )


class CopilotConfigService:
    """Leitura/escrita da configuração do Copilot no SQLite operacional."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def obter(self) -> CopilotConfigPublic:
        config, versao, updated_at = self._carregar()
        return _publico(config, versao=versao, updated_at=updated_at)

    def obter_interna(self) -> tuple[CopilotConfig, bool]:
        """Configuração completa (com segredo) e se está habilitada."""
        config, _versao, _updated = self._carregar()
        return config, config.ativo and bool(config.modelo)

    def salvar(self, config: CopilotConfig) -> CopilotConfigPublic:
        validada = validar_config(config)
        agora = datetime.now(UTC).isoformat()
        try:
            conn = get_conn(self._settings)
        except sqlite3.Error as exc:
            raise ServicoIndisponivel(
                "O banco operacional está indisponível para gravar a configuração do Copilot.",
                avisos=["sqlite_indisponivel"],
                campo="copilot",
            ) from exc
        try:
            conn.execute(CONFIGURACOES_DDL)
            conn.execute(
                """
                INSERT INTO configuracoes (chave, valor, versao, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(chave) DO UPDATE SET
                    valor = excluded.valor,
                    versao = configuracoes.versao + 1,
                    updated_at = excluded.updated_at
                """,
                (
                    CHAVE_COPILOT,
                    json.dumps(validada.model_dump(), ensure_ascii=False),
                    agora,
                    agora,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT versao, updated_at FROM configuracoes WHERE chave = ?",
                (CHAVE_COPILOT,),
            ).fetchone()
        except sqlite3.Error as exc:
            conn.rollback()
            raise ServicoIndisponivel(
                "O banco operacional está indisponível para gravar a configuração do Copilot.",
                avisos=["sqlite_indisponivel"],
                campo="copilot",
            ) from exc
        finally:
            conn.close()
        return _publico(
            validada,
            versao=int(row["versao"]) if row else 1,
            updated_at=str(row["updated_at"]) if row else agora,
        )

    def _carregar(self) -> tuple[CopilotConfig, int, str | None]:
        if not self._settings.db_path.exists():
            return CopilotConfig(), 0, None
        try:
            conn = get_conn(self._settings)
            try:
                row = conn.execute(
                    "SELECT valor, versao, updated_at FROM configuracoes WHERE chave = ?",
                    (CHAVE_COPILOT,),
                ).fetchone()
            finally:
                conn.close()
        except sqlite3.Error:
            logger.warning("SQLite indisponível ao ler configuração do Copilot; usando padrão.")
            return CopilotConfig(), 0, None
        if row is None:
            return CopilotConfig(), 0, None
        try:
            dados = json.loads(row["valor"])
            config = CopilotConfig(**dados)
            config = validar_config(config)
        except (ValueError, TypeError, ParametroInvalido):
            logger.warning("Configuração do Copilot inválida; usando padrão desligado.")
            return CopilotConfig(), 0, None
        return config, int(row["versao"]), str(row["updated_at"])


__all__ = [
    "CHAVE_COPILOT",
    "CopilotConfig",
    "CopilotConfigPublic",
    "CopilotConfigService",
    "validar_config",
]
