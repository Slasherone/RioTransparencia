"""Serviço do Rio Copilot: laço de ferramentas controladas.

O modelo **não calcula** valores. Ele escolhe uma ferramenta do catálogo; o
backend executa a consulta agregada e devolve o resultado. O laço termina
quando o modelo responde em texto ou quando ``max_iteracoes`` é atingido.

Privacidade: nenhuma ferramenta aceita SQL, escrita ou modo detalhado. O
histórico enviado é limitado e só aceita papéis ``user``/``assistant``.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from riotransparencia.api.errors import ParametroInvalido, ServicoIndisponivel
from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.api.services.monitoramento import MonitoramentoService
from riotransparencia.api.services.qualidade import QualidadeService
from riotransparencia.copilot.client import OpenAICompatibleClient
from riotransparencia.copilot.config import CopilotConfigService
from riotransparencia.copilot.tools import TOOL_SPECS, ToolExecutor
from riotransparencia.core.config import Settings

logger = logging.getLogger(__name__)

MAX_HISTORICO = 6
MAX_MENSAGEM = 2000
MAX_HISTORICO_CHARS = 6000

SYSTEM_PROMPT = """Você é o Rio Copilot, assistente local de análise da folha de pagamento da Prefeitura do Rio de Janeiro.

Regras obrigatórias:
1. Responda em português do Brasil, de forma objetiva e auditável.
2. Use apenas as ferramentas fornecidas para obter números. Nunca invente valores, fontes, competências ou indicadores.
3. Nunca peça, gere ou revele nome, matrícula, CPF, contracheque ou remuneração individual. As ferramentas só retornam agregados.
4. Não emita conclusão de irregularidade, ilegalidade ou acusação. Valor alto, outlier ou possível extrapolação de teto são hipóteses investigativas.
5. Cite a competência, o conjunto de folha, a versão/base e as limitações relevantes.
6. Se a ferramenta falhar ou o dado não existir, explique a limitação em vez de estimar.
7. Não tente executar SQL, alterar dados, criar investigações ou gravar arquivos.
8. Se a pergunta exigir dado individual, informe que essa informação não é enviada ao assistente e indique a tela apropriada da aplicação local.

Formato: resposta curta, com os números que vieram das ferramentas e uma nota de limitação quando aplicável."""


def _texto(valor: Any, limite: int) -> str:
    return str(valor or "").strip()[:limite]


class CopilotService:
    """Orquestra configuração, cliente local e ferramentas controladas."""

    def __init__(
        self,
        settings: Settings,
        config_service: CopilotConfigService,
        analytics: AnalyticsService,
        qualidade: QualidadeService,
        monitoramento: MonitoramentoService,
        metadata: MetadataService,
        *,
        client_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._settings = settings
        self._config_service = config_service
        self._analytics = analytics
        self._qualidade = qualidade
        self._monitoramento = monitoramento
        self._metadata = metadata
        self._client_factory = client_factory or OpenAICompatibleClient
        self._executor = ToolExecutor(
            settings, analytics, qualidade, monitoramento, metadata
        )

    # -- status/config ----------------------------------------------------
    def obter_config(self) -> dict[str, Any]:
        return self._config_service.obter().model_dump()

    def status(self) -> dict[str, Any]:
        config = self._config_service.obter()
        return {
            **config.model_dump(),
            "ferramentas": [spec["function"]["name"] for spec in TOOL_SPECS],
            "mensagem": (
                "Copilot ativo e configurado."
                if config.ativo and config.modelo
                else "Copilot desligado. A aplicação funciona normalmente sem ele."
            ),
        }

    def configurar(self, dados: dict[str, Any]) -> dict[str, Any]:
        from riotransparencia.copilot.config import CopilotConfig

        payload = dict(dados)
        limpar = bool(payload.pop("limpar_api_key", False))
        atual, _ = self._config_service.obter_interna()
        if limpar:
            payload["api_key"] = None
        elif not payload.get("api_key"):
            # Campo em branco mantém a chave já configurada.
            payload["api_key"] = atual.api_key
        try:
            config = CopilotConfig(**payload)
        except Exception as exc:
            raise ParametroInvalido(f"configuração inválida: {exc}", campo="config") from exc
        return self._config_service.salvar(config).model_dump()

    # -- chat -------------------------------------------------------------
    async def chat(
        self,
        *,
        mensagem: str,
        historico: list[dict[str, Any]] | None = None,
        competencia: str | None = None,
        conjunto: str | None = None,
    ) -> dict[str, Any]:
        texto = _texto(mensagem, MAX_MENSAGEM)
        if not texto:
            raise ParametroInvalido("a mensagem não pode ser vazia.", campo="mensagem")
        config, ativo = self._config_service.obter_interna()
        if not ativo:
            raise ServicoIndisponivel(
                "O Rio Copilot está desligado. Ative e configure um endpoint local "
                "em #/copilot; a aplicação continua funcionando sem ele.",
                avisos=["copilot_desativado"],
                campo="copilot",
            )
        if not config.base_url or not config.modelo:
            raise ServicoIndisponivel(
                "O Rio Copilot não está configurado (base_url/modelo ausentes).",
                avisos=["copilot_nao_configurado"],
                campo="copilot",
            )

        contexto = {
            "competencia": competencia,
            "conjunto": conjunto,
        }
        mensagens: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
        mensagens.extend(self._historico(historico))
        mensagens.append({"role": "user", "content": texto})

        client = self._client_factory(
            base_url=config.base_url,
            api_key=config.api_key,
            timeout_s=config.timeout_s,
        )
        ferramentas_usadas: list[dict[str, Any]] = []
        ultima_resposta = ""
        for iteracao in range(1, config.max_iteracoes + 1):
            dados = await client.chat(
                messages=mensagens,
                tools=TOOL_SPECS,
                model=config.modelo,
                temperature=config.temperatura,
                max_tokens=config.max_tokens,
            )
            mensagem_assistente = self._mensagem(dados)
            tool_calls = mensagem_assistente.get("tool_calls")
            conteudo = _texto(mensagem_assistente.get("content"), MAX_MENSAGEM)
            if not tool_calls:
                ultima_resposta = conteudo
                break

            mensagens.append(
                {
                    "role": "assistant",
                    "content": mensagem_assistente.get("content") or "",
                    "tool_calls": tool_calls,
                }
            )
            for chamada in tool_calls:
                nome, argumentos, call_id = self._chamada(chamada)
                resultado = self._executor.executar(nome, argumentos, contexto)
                ferramentas_usadas.append(
                    {
                        "ferramenta": nome,
                        "ok": bool(resultado.get("ok")),
                    }
                )
                mensagens.append(
                    {
                        "role": "tool",
                        "tool_call_id": call_id,
                        "name": nome,
                        "content": json.dumps(resultado, ensure_ascii=False, default=str)[:12000],
                    }
                )
            ultima_resposta = conteudo
        else:
            ultima_resposta = (
                ultima_resposta
                or "Não foi possível concluir a análise dentro do limite de etapas. "
                "Reformule a pergunta ou reduza o escopo."
            )

        return {
            "resposta": ultima_resposta,
            "modelo": config.modelo,
            "iteracoes": iteracao,
            "ferramentas": ferramentas_usadas,
            "contexto": {
                "competencia": competencia,
                "conjunto": conjunto,
            },
            "limitacoes": [
                "Resposta gerada por modelo local; confira os números nas telas de origem.",
                "O assistente não recebe dados individuais e não substitui análise humana.",
            ],
        }

    # -- internos ---------------------------------------------------------
    @staticmethod
    def _historico(historico: list[dict[str, Any]] | None) -> list[dict[str, str]]:
        if not historico:
            return []
        resultado: list[dict[str, str]] = []
        total = 0
        for item in historico[-MAX_HISTORICO:]:
            if not isinstance(item, dict):
                continue
            papel = item.get("role")
            if papel not in {"user", "assistant"}:
                continue
            conteudo = _texto(item.get("content"), MAX_MENSAGEM)
            if not conteudo:
                continue
            total += len(conteudo)
            if total > MAX_HISTORICO_CHARS:
                break
            resultado.append({"role": papel, "content": conteudo})
        return resultado

    @staticmethod
    def _mensagem(dados: dict[str, Any]) -> dict[str, Any]:
        escolhas = dados.get("choices")
        if not isinstance(escolhas, list) or not escolhas:
            raise ServicoIndisponivel(
                "O endpoint local do Copilot não retornou 'choices'. "
                "Confirme a compatibilidade OpenAI do servidor.",
                avisos=["copilot_resposta_invalida"],
                campo="copilot",
            )
        primeira = escolhas[0] if isinstance(escolhas[0], dict) else {}
        mensagem = primeira.get("message")
        if not isinstance(mensagem, dict):
            raise ServicoIndisponivel(
                "O endpoint local do Copilot não retornou 'message'.",
                avisos=["copilot_resposta_invalida"],
                campo="copilot",
            )
        return mensagem

    @staticmethod
    def _chamada(chamada: Any) -> tuple[str, dict[str, Any], str]:
        if not isinstance(chamada, dict):
            raise ServicoIndisponivel(
                "O endpoint local devolveu uma chamada de ferramenta inválida.",
                avisos=["copilot_resposta_invalida"],
                campo="copilot",
            )
        funcao = chamada.get("function") or {}
        nome = str(funcao.get("name") or "")
        call_id = str(chamada.get("id") or f"call_{nome}")
        argumentos_texto = funcao.get("arguments") or "{}"
        try:
            argumentos = (
                json.loads(argumentos_texto)
                if isinstance(argumentos_texto, str)
                else argumentos_texto
            )
        except (TypeError, ValueError):
            argumentos = {}
        if not isinstance(argumentos, dict):
            argumentos = {}
        return nome, argumentos, call_id


__all__ = ["SYSTEM_PROMPT", "CopilotService"]
