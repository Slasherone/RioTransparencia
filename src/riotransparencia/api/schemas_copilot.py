"""Modelos Pydantic do Rio Copilot (configuração, chat e ferramentas)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CopilotConfigRequest(_Modelo):
    """Payload de ``PUT /api/copilot/config``."""

    ativo: bool = False
    base_url: str = "http://127.0.0.1:11434/v1"
    modelo: str = "llama3.2"
    api_key: str | None = None
    limpar_api_key: bool = False
    timeout_s: int = Field(default=60, ge=5, le=180)
    temperatura: float = Field(default=0.2, ge=0.0, le=2.0)
    max_tokens: int = Field(default=800, ge=64, le=4096)
    max_iteracoes: int = Field(default=4, ge=1, le=8)
    permitir_remoto: bool = False


class CopilotConfigResponse(_Modelo):
    """Configuração pública (sem o segredo)."""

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


class CopilotStatusResponse(_Modelo):
    """Status do Copilot e catálogo de ferramentas."""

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
    ferramentas: list[str] = Field(default_factory=list)
    mensagem: str


class CopilotMensagem(_Modelo):
    """Mensagem de histórico aceita pelo chat."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class CopilotChatRequest(_Modelo):
    """Payload de ``POST /api/copilot/chat``."""

    mensagem: str = Field(min_length=1, max_length=2000)
    historico: list[CopilotMensagem] = Field(default_factory=list, max_length=6)
    competencia: str | None = Field(default=None, pattern=r"^\d{6}$")
    conjunto: str | None = Field(
        default=None, pattern=r"^[a-z0-9_]+(@[0-9]+)?$"
    )


class FerramentaUsada(_Modelo):
    """Ferramenta acionada pelo modelo durante a resposta."""

    ferramenta: str
    ok: bool


class CopilotChatResponse(_Modelo):
    """Resposta do Copilot, com proveniência das ferramentas usadas."""

    resposta: str
    modelo: str
    iteracoes: int
    ferramentas: list[FerramentaUsada] = Field(default_factory=list)
    contexto: dict[str, Any] = Field(default_factory=dict)
    limitacoes: list[str] = Field(default_factory=list)


class FerramentaInfo(_Modelo):
    """Metadados de uma ferramenta exposta ao modelo."""

    nome: str
    descricao: str
    parametros: dict[str, Any] = Field(default_factory=dict)
