"""Rotas de exportação geral (CSV/XLSX/PDF) de indicadores agregados."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Response

from riotransparencia.api.deps import get_exportacoes_service
from riotransparencia.api.schemas_exportacoes import (
    ExportacaoIndicador,
    ExportacaoRequest,
    ExportacoesIndicadoresResponse,
)
from riotransparencia.api.services.exportacoes import ExportacoesService

router = APIRouter(prefix="/exportacoes", tags=["exportacoes"])

ServiceDep = Annotated[ExportacoesService, Depends(get_exportacoes_service)]


@router.get("/indicadores", response_model=ExportacoesIndicadoresResponse)
def listar_indicadores(service: ServiceDep) -> ExportacoesIndicadoresResponse:
    """Catálogo fechado de indicadores agregados exportáveis."""
    itens = [ExportacaoIndicador(**item) for item in service.indicadores]
    return ExportacoesIndicadoresResponse(total=len(itens), indicadores=itens)


@router.post("", response_class=Response)
def exportar(payload: ExportacaoRequest, service: ServiceDep) -> Response:
    """Gera o documento; todo arquivo inclui metadados, fórmula e limitações."""
    conteudo, media_type, nome = service.exportar(
        indicador=payload.indicador,
        formato=payload.formato,
        parametros=payload.parametros,
    )
    return Response(
        content=conteudo,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{nome}"',
            "Cache-Control": "no-store",
        },
    )
