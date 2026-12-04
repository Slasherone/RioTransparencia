"""Serviço analítico somente leitura (fachada após a refatoração da Fase 10).

O comportamento é o mesmo da versão monolítica anterior. A implementação foi
dividida em mixins por domínio, e constantes/helpers/cache vivem em
``analytics_common.py``. A API pública (``AnalyticsService`` e as constantes
reexportadas) permanece estável para routers e testes.
"""

from __future__ import annotations

from riotransparencia.api.services.analytics_agregados import AnalyticsAgregadosMixin
from riotransparencia.api.services.analytics_base import AnalyticsBaseMixin
from riotransparencia.api.services.analytics_common import (
    CACHE_TTL_SECONDS,
    CONJUNTO_PADRAO,
    FAIXAS_ANOMALIA_VALOR,
    FAIXAS_PADRAO,
    FAIXAS_SUPERSALARIO_PADRAO,
    K_MINIMO_PADRAO,
    LIMIAR_PADRAO,
    LIMIAR_VARIACAO_MAXIMO,
    LIMIAR_VARIACAO_PADRAO,
    METRICAS_EVOLUCAO,
    METRICAS_SERIE,
)
from riotransparencia.api.services.analytics_individuo import AnalyticsIndividuoMixin
from riotransparencia.api.services.analytics_orgaos import AnalyticsOrgaosMixin
from riotransparencia.api.services.analytics_risco import AnalyticsRiscoMixin


class AnalyticsService(
    AnalyticsBaseMixin,
    AnalyticsAgregadosMixin,
    AnalyticsOrgaosMixin,
    AnalyticsRiscoMixin,
    AnalyticsIndividuoMixin,
):
    """Serviço analítico composto pelos mixins de domínio (mesmo contrato)."""


__all__ = [
    "CACHE_TTL_SECONDS",
    "CONJUNTO_PADRAO",
    "FAIXAS_ANOMALIA_VALOR",
    "FAIXAS_PADRAO",
    "FAIXAS_SUPERSALARIO_PADRAO",
    "K_MINIMO_PADRAO",
    "LIMIAR_PADRAO",
    "LIMIAR_VARIACAO_MAXIMO",
    "LIMIAR_VARIACAO_PADRAO",
    "METRICAS_EVOLUCAO",
    "METRICAS_SERIE",
    "AnalyticsService",
]
