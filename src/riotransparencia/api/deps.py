"""Dependências FastAPI (injeção do serviço de metadados por aplicação)."""

from __future__ import annotations

from typing import cast

from fastapi import Request

from riotransparencia.api.services.metadata import MetadataService


def get_metadata_service(request: Request) -> MetadataService:
    """Recupera o serviço criado em ``create_app`` (sem estado global mutável)."""
    return cast(MetadataService, request.app.state.metadata_service)
