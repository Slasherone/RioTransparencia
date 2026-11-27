"""Configurações operacionais versionadas (spec §17, primeira entrega).

Nesta entrega apenas as **faixas analíticas de remuneração** são configuráveis.
Os valores são parâmetros de recorte, **nunca** limites jurídicos. A escrita é
restrita ao SQLite operacional; o armazenamento analítico permanece imutável.

O histórico completo de valores não é armazenado nesta entrega: cada ``PUT``
incrementa ``versao`` e atualiza ``updated_at``, mantendo apenas a versão
corrente. O envelope das respostas registra os filtros aplicados. Não há
alteração retroativa de resultados: uma nova consulta usa a versão vigente.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from itertools import pairwise

from riotransparencia.api.errors import ParametroInvalido, ServicoIndisponivel
from riotransparencia.api.schemas import ConfigFaixasResponse
from riotransparencia.core.config import Settings
from riotransparencia.db.bootstrap import CONFIGURACOES_DDL, get_conn

logger = logging.getLogger(__name__)

CHAVE_FAIXAS = "faixas_remuneracao"
FAIXAS_PADRAO: tuple[str, ...] = ("20000.00", "30000.00", "40000.00", "50000.00")
MAX_FAIXAS = 10
MAX_VALOR = Decimal(1000000000)
_QUANTUM = Decimal("0.01")
_RE_DECIMAL = re.compile(r"^\d{1,12}(?:[.,]\d{1,2})?$")


def _canonico(valor: str) -> Decimal:
    texto = str(valor or "").strip()
    if _RE_DECIMAL.match(texto) is None:
        raise ParametroInvalido(
            "cada faixa deve ser um valor decimal positivo com até 2 casas.",
            campo="faixas",
        )
    try:
        numero = Decimal(texto.replace(",", "."))
    except InvalidOperation as exc:
        raise ParametroInvalido("faixa inválida.", campo="faixas") from exc
    if not numero.is_finite() or numero <= 0 or numero > MAX_VALOR:
        raise ParametroInvalido(
            "faixas devem ser positivas e menores ou iguais a 1 bilhão.",
            campo="faixas",
        )
    return numero.quantize(_QUANTUM, rounding=ROUND_HALF_UP)


def validar_faixas(faixas: list[str] | tuple[str, ...]) -> list[str]:
    """Valida ordem crescente estrita e devolve valores canônicos."""
    if not faixas:
        raise ParametroInvalido("informe ao menos uma faixa.", campo="faixas")
    if len(faixas) > MAX_FAIXAS:
        raise ParametroInvalido(
            f"no máximo {MAX_FAIXAS} faixas por configuração.", campo="faixas"
        )
    numeros = [_canonico(valor) for valor in faixas]
    for anterior, atual in pairwise(numeros):
        if atual <= anterior:
            raise ParametroInvalido(
                "as faixas devem ser estritamente crescentes e sem repetição.",
                campo="faixas",
            )
    return [format(numero, ".2f") for numero in numeros]


class ConfiguracoesService:
    """Leitura/escrita das configurações operacionais versionadas."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _conn(self):
        return get_conn(self._settings)

    def _padrao(self) -> ConfigFaixasResponse:
        return ConfigFaixasResponse(
            faixas=list(FAIXAS_PADRAO),
            versao=0,
            origem="padrao",
            updated_at=None,
        )

    def obter_faixas(self) -> ConfigFaixasResponse:
        if not self._settings.db_path.exists():
            return self._padrao()
        try:
            conn = self._conn()
            try:
                row = conn.execute(
                    "SELECT valor, versao, updated_at FROM configuracoes WHERE chave = ?",
                    (CHAVE_FAIXAS,),
                ).fetchone()
            finally:
                conn.close()
        except sqlite3.Error:
            logger.warning("SQLite indisponível ao ler faixas; usando padrão.")
            return self._padrao()
        if row is None:
            return self._padrao()
        try:
            faixas = json.loads(row["valor"])
            if not isinstance(faixas, list) or not faixas:
                raise ValueError("valor inválido")
            canonicas = validar_faixas([str(item) for item in faixas])
        except (ValueError, TypeError, ParametroInvalido):
            logger.warning("Configuração de faixas inválida no SQLite; usando padrão.")
            return self._padrao()
        return ConfigFaixasResponse(
            faixas=canonicas,
            versao=int(row["versao"]),
            origem="configurado",
            updated_at=str(row["updated_at"]),
        )

    def salvar_faixas(self, faixas: list[str]) -> ConfigFaixasResponse:
        canonicas = validar_faixas(faixas)
        agora = datetime.now(UTC).isoformat()
        try:
            conn = self._conn()
        except sqlite3.Error as exc:
            raise ServicoIndisponivel(
                "O banco operacional está indisponível para gravar a configuração.",
                avisos=["sqlite_indisponivel"],
                campo="faixas",
            ) from exc
        try:
            conn.execute(CONFIGURACOES_DDL)
            conn.execute(
                """
                INSERT INTO configuracoes (chave, valor, versao, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(chave) DO UPDATE SET
                    valor = excluded.valor,
                    versao = configuracoes.versao + 1,
                    updated_at = excluded.updated_at
                """,
                (
                    CHAVE_FAIXAS,
                    json.dumps(canonicas, ensure_ascii=False),
                    agora,
                    agora,
                ),
            )
            conn.commit()
            row = conn.execute(
                "SELECT versao, updated_at FROM configuracoes WHERE chave = ?",
                (CHAVE_FAIXAS,),
            ).fetchone()
        except sqlite3.Error as exc:
            conn.rollback()
            raise ServicoIndisponivel(
                "O banco operacional está indisponível para gravar a configuração.",
                avisos=["sqlite_indisponivel"],
                campo="faixas",
            ) from exc
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return ConfigFaixasResponse(
            faixas=canonicas,
            versao=int(row["versao"]),
            origem="configurado",
            updated_at=str(row["updated_at"]),
        )


__all__ = [
    "CHAVE_FAIXAS",
    "FAIXAS_PADRAO",
    "MAX_FAIXAS",
    "ConfiguracoesService",
    "validar_faixas",
]
