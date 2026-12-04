"""Recuperação da sessão DuckDB compartilhada (defeito de conexão fechada).

A API e consumidores locais compartilham a sessão cacheada de
``etl.views.open_session``. Se alguém chamar ``close()`` (script, diagnóstico,
``reset_sessions``) ou se a conexão morrer, as rotas analíticas devem reabrir
uma única vez; se a reabertura falhar, responder 503 limpo — nunca 500 com
stack trace.
"""

from __future__ import annotations

import duckdb
import pytest
from analytics_fixtures import criar_base

from riotransparencia.api.services import analytics_base as service_module
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import open_session, reset_sessions


def test_open_session_devolve_nova_sessao_apos_close(tmp_path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    criar_base(settings)
    try:
        primeira = open_session(settings)
        primeira.close()
        primeira.close()  # idempotente
        assert primeira.closed is True
        with pytest.raises(duckdb.ConnectionException):
            primeira.query("SELECT 1")

        segunda = open_session(settings)
        assert segunda is not primeira
        assert segunda.closed is False
        assert segunda.query("SELECT 1") == [(1,)]
    finally:
        reset_sessions()


def test_close_antes_de_qualquer_consulta(cliente) -> None:
    service = cliente.app.state.analytics_service
    antiga = service.session
    antiga.close()
    assert antiga.closed is True
    # O property já devolve uma sessão nova antes de qualquer consulta.
    assert service.session is not antiga
    assert service.session.closed is False

    # Metadados ainda não estão em cache: a validação também precisa reabrir.
    resposta = cliente.get("/api/analytics/teto?competencia=202601")
    assert resposta.status_code == 200
    assert resposta.json()["classificacao"]["total"] == 5


def test_close_da_sessao_compartilhada_nao_derruba_api(cliente) -> None:
    # Aquece o serviço e o cache de metadados.
    assert cliente.get("/api/analytics/teto?competencia=202601").status_code == 200
    service = cliente.app.state.analytics_service
    antiga = service.session
    antiga.close()
    assert antiga.closed is True

    # Rota ainda não cacheada para o teto: força consulta e reabertura.
    teto = cliente.get("/api/analytics/teto?competencia=202602")
    assert teto.status_code == 200
    assert teto.json()["classificacao"]["total"] == 4
    assert service.session is not antiga
    assert service.session.closed is False

    # Fecha de novo e consulta uma rota diferente, como no repro original.
    service.session.close()
    anomalias = cliente.get("/api/analytics/anomalias?competencia=202601")
    assert anomalias.status_code == 200
    assert anomalias.json()["total_registros"] == 5
    assert service.session.closed is False


def test_reset_sessions_externo_e_recuperado_na_proxima_rota(cliente) -> None:
    assert cliente.get("/api/analytics/teto?competencia=202601").status_code == 200
    service = cliente.app.state.analytics_service
    reset_sessions()
    assert service._session is not None
    assert service._session.closed is True

    resposta = cliente.get("/api/analytics/anomalias?competencia=202601")
    assert resposta.status_code == 200
    assert resposta.json()["total_registros"] == 5
    assert service.session.closed is False


def test_conexao_morta_sem_marcar_closed_e_reaberta_com_retry(cliente) -> None:
    assert cliente.get("/api/analytics/teto?competencia=202601").status_code == 200
    service = cliente.app.state.analytics_service
    antiga = service.session
    # Simula falha interna do DuckDB: fecha a conexão sem marcar a sessão.
    antiga.connection.close()

    resposta = cliente.get("/api/analytics/anomalias?competencia=202602")
    assert resposta.status_code == 200
    assert resposta.json()["total_registros"] == 4
    assert service.session is not antiga
    assert service.session.closed is False


def test_503_com_problem_detail_quando_reabertura_falha(cliente, monkeypatch) -> None:
    assert cliente.get("/api/analytics/teto?competencia=202601").status_code == 200
    service = cliente.app.state.analytics_service
    service.session.connection.close()

    def falhar(*args, **kwargs):
        raise duckdb.Error("falha simulada na reabertura")

    monkeypatch.setattr(service_module, "open_session", falhar)

    resposta = cliente.get("/api/analytics/anomalias?competencia=202602")
    assert resposta.status_code == 503
    corpo = resposta.json()
    assert corpo["tipo"] == "servico_indisponivel"
    assert corpo["titulo"] == "Serviço indisponível"
    assert corpo["detalhe"]
    assert corpo["campo"] is None
    assert corpo["correlation_id"]
    assert "sessao_analitica_indisponivel" in corpo["avisos"]
    assert "reabertura_apos_falha_duckdb" in corpo["avisos"]
    assert "Traceback" not in resposta.text
