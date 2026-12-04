"""Cliente mínimo para endpoints locais compatíveis com OpenAI.

Usa ``POST {base_url}/chat/completions`` com *tool calling*. Não registra
mensagens, chave ou conteúdo em log. Erros de rede/HTTP viram
``ServicoIndisponivel`` com mensagem curta e sem corpo sensível.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from riotransparencia.api.errors import ServicoIndisponivel

logger = logging.getLogger(__name__)

MAX_ERRO_DETALHE = 300


class OpenAICompatibleClient:
    """Cliente HTTP síncrono-assíncrono para um servidor OpenAI-compatible."""

    def __init__(self, *, base_url: str, api_key: str | None, timeout_s: int = 60) -> None:
        self._base = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout_s

    async def chat(
        self,
        *,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        model: str,
        temperature: float,
        max_tokens: int,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resposta = await client.post(
                    f"{self._base}/chat/completions", json=payload, headers=headers
                )
        except httpx.TimeoutException as exc:
            raise ServicoIndisponivel(
                f"O endpoint local do Copilot não respondeu em {self._timeout} s.",
                avisos=["copilot_timeout"],
                campo="copilot",
            ) from exc
        except httpx.HTTPError as exc:
            logger.info("Falha de rede no Copilot: %s", type(exc).__name__)
            raise ServicoIndisponivel(
                "Não foi possível conectar ao endpoint local do Copilot. "
                "Confirme se o servidor (Ollama/LM Studio) está ativo.",
                avisos=["copilot_offline"],
                campo="copilot",
            ) from exc

        if resposta.status_code >= 400:
            detalhe = resposta.text[:MAX_ERRO_DETALHE]
            logger.info("Endpoint do Copilot respondeu HTTP %s.", resposta.status_code)
            raise ServicoIndisponivel(
                f"O endpoint local do Copilot respondeu HTTP {resposta.status_code}: {detalhe}",
                avisos=["copilot_http_error"],
                campo="copilot",
            )
        try:
            dados = resposta.json()
        except ValueError as exc:
            raise ServicoIndisponivel(
                "O endpoint local do Copilot devolveu uma resposta que não é JSON.",
                avisos=["copilot_resposta_invalida"],
                campo="copilot",
            ) from exc
        if not isinstance(dados, dict):
            raise ServicoIndisponivel(
                "O endpoint local do Copilot devolveu uma resposta inesperada.",
                avisos=["copilot_resposta_invalida"],
                campo="copilot",
            )
        return dados


__all__ = ["OpenAICompatibleClient"]
