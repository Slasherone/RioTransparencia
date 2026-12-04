"""Fase 9 — Rio Copilot: configuração local, guardrails e ferramentas agregadas.

Todos os dados são sintéticos. O cliente OpenAI-compatible é substituído por um
fake; nenhuma chamada externa é feita.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from analytics_fixtures import chaves_json, criar_base
from fastapi.testclient import TestClient

from riotransparencia.api.errors import ParametroInvalido
from riotransparencia.api.main import create_app
from riotransparencia.copilot.config import CopilotConfigService
from riotransparencia.copilot.service import CopilotService
from riotransparencia.copilot.tools import ToolExecutor
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import reset_sessions

SENTINELA_NOME = "PESSOA_SINTETICA_01"
SENTINELA_MATRICULA = "00010001"


class FakeClient:
    """Cliente OpenAI-compatible falso, com respostas roteirizadas."""

    def __init__(self, respostas: list[dict]):
        self.respostas = list(respostas)
        self.chamadas: list[dict] = []

    async def chat(self, **kwargs):
        self.chamadas.append(kwargs)
        if not self.respostas:
            return {"choices": [{"message": {"role": "assistant", "content": "fim"}}]}
        return self.respostas.pop(0)


def _app(tmp_path: Path, fake: FakeClient):
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    app = create_app(settings)
    service = CopilotService(
        settings,
        CopilotConfigService(settings),
        app.state.analytics_service,
        app.state.qualidade_service,
        app.state.monitoramento_service,
        app.state.metadata_service,
        client_factory=lambda **_kwargs: fake,
    )
    app.state.copilot_service = service
    return app, settings


@pytest.fixture()
def cliente_copilot(tmp_path: Path):
    fake = FakeClient(
        [
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "resumo_folha",
                                        "arguments": json.dumps({"competencia": "202601"}),
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Em 202601, o resumo agregado foi calculado pela ferramenta.",
                        }
                    }
                ]
            },
        ]
    )
    app, _settings = _app(tmp_path, fake)
    client = TestClient(app)
    client.fake = fake  # type: ignore[attr-defined]
    try:
        yield client
    finally:
        reset_sessions()


def _chaves(obj) -> set[str]:
    return {chave.lower() for chave in chaves_json(obj)}


def test_status_desligado_por_padrao(cliente_copilot: TestClient):
    corpo = cliente_copilot.get("/api/copilot/status").json()
    assert corpo["ativo"] is False
    assert corpo["endpoint_local"] is True
    assert corpo["api_key_configurada"] is False
    assert "resumo_folha" in corpo["ferramentas"]
    assert "ranking" not in corpo["ferramentas"]
    assert "perfil" not in corpo["ferramentas"]


def test_config_bloqueia_endpoint_remoto_por_padrao(cliente_copilot: TestClient):
    resposta = cliente_copilot.put(
        "/api/copilot/config",
        json={
            "ativo": True,
            "base_url": "https://api.exemplo.com/v1",
            "modelo": "modelo-x",
        },
    )
    assert resposta.status_code == 422
    assert "local" in resposta.json()["detalhe"].lower()


def test_config_grava_e_nao_expoe_segredo(cliente_copilot: TestClient):
    resposta = cliente_copilot.put(
        "/api/copilot/config",
        json={
            "ativo": True,
            "base_url": "http://127.0.0.1:11434/v1",
            "modelo": "llama3.2",
            "api_key": "segredo-local",
            "timeout_s": 30,
        },
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["ativo"] is True
    assert corpo["api_key_configurada"] is True
    assert corpo["versao"] == 1
    assert "api_key" not in corpo

    publico = cliente_copilot.get("/api/copilot/config").json()
    assert "api_key" not in publico
    assert publico["modelo"] == "llama3.2"
    assert SENTINELA_NOME not in json.dumps(publico)


def test_config_preserva_e_remove_chave(cliente_copilot: TestClient):
    base = {
        "ativo": True,
        "base_url": "http://127.0.0.1:11434/v1",
        "modelo": "llama3.2",
        "api_key": "segredo",
    }
    assert cliente_copilot.put("/api/copilot/config", json=base).status_code == 200
    # Campo em branco mantém a chave.
    sem_chave = dict(base)
    sem_chave.pop("api_key")
    preservado = cliente_copilot.put("/api/copilot/config", json=sem_chave).json()
    assert preservado["api_key_configurada"] is True
    # Remoção explícita.
    removido = cliente_copilot.put(
        "/api/copilot/config", json={**base, "api_key": None, "limpar_api_key": True}
    ).json()
    assert removido["api_key_configurada"] is False


def test_config_permite_remoto_com_flag_explicita(cliente_copilot: TestClient):
    resposta = cliente_copilot.put(
        "/api/copilot/config",
        json={
            "ativo": True,
            "base_url": "https://api.exemplo.com/v1",
            "modelo": "modelo-x",
            "permitir_remoto": True,
        },
    )
    assert resposta.status_code == 200
    assert resposta.json()["endpoint_local"] is False
    assert resposta.json()["permitir_remoto"] is True


def test_chat_desligado_responde_503(cliente_copilot: TestClient):
    resposta = cliente_copilot.post(
        "/api/copilot/chat", json={"mensagem": "Como está a folha?"}
    )
    assert resposta.status_code == 503
    assert "copilot_desativado" in resposta.json()["avisos"]


def test_chat_usa_ferramenta_agregada(cliente_copilot: TestClient):
    cliente_copilot.put(
        "/api/copilot/config",
        json={
            "ativo": True,
            "base_url": "http://127.0.0.1:11434/v1",
            "modelo": "llama3.2",
        },
    )
    resposta = cliente_copilot.post(
        "/api/copilot/chat",
        json={"mensagem": "Resuma a folha de 202601", "competencia": "202601"},
    )
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert "ferramenta" in corpo["resposta"].lower() or "resumo" in corpo["resposta"].lower()
    assert corpo["ferramentas"] == [{"ferramenta": "resumo_folha", "ok": True}]
    assert SENTINELA_NOME not in resposta.text
    assert SENTINELA_MATRICULA not in resposta.text

    fake: FakeClient = cliente_copilot.fake  # type: ignore[attr-defined]
    assert len(fake.chamadas) == 2
    segunda = fake.chamadas[1]["messages"]
    tool_messages = [m for m in segunda if m.get("role") == "tool"]
    assert tool_messages, "o resultado da ferramenta deve voltar ao modelo"
    payload = json.loads(tool_messages[0]["content"])
    assert payload["ok"] is True
    chaves = _chaves(payload["dados"])
    assert chaves.isdisjoint({"nome", "matricula", "cpf", "cnpj", "rg", "valor", "valores"})


def test_chat_rejeita_historico_com_papel_invalido(cliente_copilot: TestClient):
    resposta = cliente_copilot.post(
        "/api/copilot/chat",
        json={
            "mensagem": "oi",
            "historico": [{"role": "tool", "content": "x"}],
        },
    )
    assert resposta.status_code == 422


def test_ferramentas_sao_somente_agregadas(cliente_copilot: TestClient):
    resposta = cliente_copilot.get("/api/copilot/ferramentas")
    assert resposta.status_code == 200
    nomes = {item["nome"] for item in resposta.json()}
    assert "resumo_folha" in nomes
    assert "qualidade_indicadores" in nomes
    for proibida in ("ranking", "perfil", "comparacao", "timeline", "anomalias_registros"):
        assert proibida not in nomes


def test_executor_rejeita_ferramenta_desconhecida(tmp_path: Path):
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    app = create_app(settings)
    executor = ToolExecutor(
        settings,
        app.state.analytics_service,
        app.state.qualidade_service,
        app.state.monitoramento_service,
        app.state.metadata_service,
    )
    with pytest.raises(ParametroInvalido):
        executor.executar("executar_sql", {"sql": "select * from v_pagamento"}, {})
    with pytest.raises(ParametroInvalido):
        executor.executar("ranking", {}, {})
