"""Guardas de scripts operacionais (sem executar download nem servidor)."""

from __future__ import annotations

from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_run_backend_desabilita_access_log() -> None:
    """A query string das rotas detalhadas não deve ir para o access log."""
    texto = (RAIZ / "scripts" / "run_backend.ps1").read_text(encoding="ascii")
    assert "--no-access-log" in texto


def test_scripts_ipca_sao_ascii() -> None:
    for nome in ("update_ipca.ps1", "ipca_status.ps1"):
        texto = (RAIZ / "scripts" / nome).read_text(encoding="ascii")
        assert "riotransparencia.analytics.ipca" in texto
