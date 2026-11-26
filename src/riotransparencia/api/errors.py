"""Erros de domínio e formato único de resposta (problem details)."""

from __future__ import annotations

from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class RecursoNaoEncontrado(Exception):
    """Recurso inexistente; a rota traduz em HTTP 404."""

    def __init__(self, detalhe: str, *, campo: str | None = None) -> None:
        super().__init__(detalhe)
        self.detalhe = detalhe
        self.campo = campo


def registrar_handlers(app: FastAPI) -> None:
    """Registra o handler de 404 no formato ``ProblemDetail``."""

    @app.exception_handler(RecursoNaoEncontrado)
    async def _tratar_nao_encontrado(request: Request, exc: RecursoNaoEncontrado) -> JSONResponse:
        correlation_id = request.headers.get("x-correlation-id") or uuid4().hex
        return JSONResponse(
            status_code=404,
            content={
                "tipo": "nao_encontrado",
                "titulo": "Recurso não encontrado",
                "detalhe": exc.detalhe,
                "campo": exc.campo,
                "correlation_id": correlation_id,
            },
        )
