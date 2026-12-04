"""Rio Copilot — assistente local opcional (OpenAI-compatible).

O pacote não é importado pelo restante da aplicação além da fiação em
``api.main``. Quando desligado, nenhuma chamada de rede é feita.
"""

from __future__ import annotations

from riotransparencia.copilot.client import OpenAICompatibleClient
from riotransparencia.copilot.config import (
    CopilotConfig,
    CopilotConfigPublic,
    CopilotConfigService,
)
from riotransparencia.copilot.service import CopilotService
from riotransparencia.copilot.tools import TOOL_SPECS, ToolExecutor

__all__ = [
    "TOOL_SPECS",
    "CopilotConfig",
    "CopilotConfigPublic",
    "CopilotConfigService",
    "CopilotService",
    "OpenAICompatibleClient",
    "ToolExecutor",
]
