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


class ParametroInvalido(Exception):
    """Parâmetro sintaticamente válido na rota, mas inválido no domínio (HTTP 422)."""

    def __init__(self, detalhe: str, *, campo: str | None = None) -> None:
        super().__init__(detalhe)
        self.detalhe = detalhe
        self.campo = campo


def _problem_detail(
    request: Request, *, tipo: str, titulo: str, detalhe: str, campo: str | None
) -> dict:
    correlation_id = request.headers.get("x-correlation-id") or uuid4().hex
    return {
        "tipo": tipo,
        "titulo": titulo,
        "detalhe": detalhe,
        "campo": campo,
        "correlation_id": correlation_id,
    }


def registrar_handlers(app: FastAPI) -> None:
    """Registra os handlers de 404 e 422 no formato ``ProblemDetail``."""

    @app.exception_handler(RecursoNaoEncontrado)
    async def _tratar_nao_encontrado(request: Request, exc: RecursoNaoEncontrado) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content=_problem_detail(
                request,
                tipo="nao_encontrado",
                titulo="Recurso não encontrado",
                detalhe=exc.detalhe,
                campo=exc.campo,
            ),
        )

    @app.exception_handler(ParametroInvalido)
    async def _tratar_parametro_invalido(request: Request, exc: ParametroInvalido) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=_problem_detail(
                request,
                tipo="parametro_invalido",
                titulo="Parâmetro inválido",
                detalhe=exc.detalhe,
                campo=exc.campo,
            ),
        )
