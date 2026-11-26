"""Detecção de anomalias por IQR e z-score — funções puras, sem I/O.

Regras conceituais (obrigatórias, valem para toda a API):

- **outlier não é irregularidade**. Um valor estatisticamente atípico não prova
  ilícito, erro de pagamento nem descumprimento de norma (``AGENTS.md`` §4 e
  prompt mestre §9.7);
- a **unidade é registro de pagamento**, nunca pessoa. A mesma matrícula pode
  ter mais de um registro na mesma competência (multiplicidade de chave
  preservada, D027), e múltiplos vínculos não são consolidados (D025);
- duplicidades exatas são preservadas; valores repetidos podem inflar contagens
  e deslocar quartis/desvio-padrão;
- os métodos são complementares e não substituem análise individual nem
  conhecimento da natureza de cada parcela.

Definições usadas aqui (idênticas às da consulta SQL da API):

- quantil por **interpolação linear** da estatística de ordem: índice
  ``(n - 1) * q`` sobre a sequência ordenada (mesma convenção do
  ``quantile_cont`` do DuckDB);
- IQR: ``q1 = Q(0.25)``, ``q3 = Q(0.75)``, ``iqr = q3 - q1``;
  ``limite_inferior = q1 - k * iqr`` e ``limite_superior = q3 + k * iqr``,
  com ``k`` configurável (padrão 1,5). Só é outlier o valor **estritamente**
  fora dos limites (``<`` ou ``>``), então o próprio limite não é marcado;
- z-score: ``media`` e **desvio-padrão populacional**
  (``sqrt(sum((x - media)^2) / n)``); limites ``media ± limiar * desvio``.
  Com desvio zero (todos os valores iguais), nenhum valor é marcado.

As duas caudas são contabilizadas: valores muito baixos também podem ser
sinalizados. Na API, ``outliers_inferiores`` e ``outliers_superiores`` são
expostos separadamente para que nenhuma cauda seja escondida.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Literal

Metodo = Literal["iqr", "zscore"]


def _decimal(value: Decimal | str | float) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise TypeError("valores booleanos não são medidas válidas.")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:  # pragma: no cover - defensivo
        raise ValueError(f"valor não conversível em Decimal: {value!r}.") from exc


def _as_decimais(valores: Sequence[Decimal | int | str | float]) -> list[Decimal]:
    return [_decimal(valor) for valor in valores]


def quantile_linear(
    valores: Sequence[Decimal | int | str | float], q: Decimal | float | str
) -> Decimal | None:
    """Quantil por interpolação linear ``(n - 1) * q`` da sequência ordenada.

    Devolve ``None`` para sequência vazia. ``q`` deve estar em ``[0, 1]``.
    """
    quantil = _decimal(q)
    if quantil < 0 or quantil > 1:
        raise ValueError(f"quantil fora de [0, 1]: {quantil}.")
    ordenados = sorted(_as_decimais(valores))
    if not ordenados:
        return None
    posicao = Decimal(len(ordenados) - 1) * quantil
    inferior = int(posicao)
    superior = min(inferior + 1, len(ordenados) - 1)
    peso = posicao - Decimal(inferior)
    base = ordenados[inferior]
    if peso == 0:
        return base
    return base + (ordenados[superior] - base) * peso


def _media(valores: list[Decimal]) -> Decimal:
    return sum(valores, Decimal(0)) / Decimal(len(valores))


def _desvio_populacional(valores: list[Decimal], media: Decimal) -> Decimal:
    if not valores:
        return Decimal(0)
    variancia = sum(((valor - media) ** 2 for valor in valores), Decimal(0)) / Decimal(
        len(valores)
    )
    return variancia.sqrt()


@dataclass(frozen=True)
class AnomaliaResumo:
    """Resultado de um método de detecção sobre uma sequência de valores."""

    metodo: Metodo
    limiar: Decimal
    n: int
    limite_inferior: Decimal | None
    limite_superior: Decimal | None
    outliers_inferiores: int
    outliers_superiores: int
    indices: tuple[int, ...] = ()
    valores: tuple[Decimal, ...] = ()
    referencia: dict[str, Decimal] = field(default_factory=dict)

    @property
    def outliers(self) -> int:
        """Total de valores marcados (as duas caudas)."""
        return self.outliers_inferiores + self.outliers_superiores


def _resultado(
    *,
    metodo: Metodo,
    limiar: Decimal,
    valores: list[Decimal],
    limite_inferior: Decimal | None,
    limite_superior: Decimal | None,
    referencia: dict[str, Decimal],
) -> AnomaliaResumo:
    indices: list[int] = []
    marcados: list[Decimal] = []
    inferiores = 0
    superiores = 0
    for indice, valor in enumerate(valores):
        abaixo = limite_inferior is not None and valor < limite_inferior
        acima = limite_superior is not None and valor > limite_superior
        if abaixo:
            inferiores += 1
        if acima:
            superiores += 1
        if abaixo or acima:
            indices.append(indice)
            marcados.append(valor)
    return AnomaliaResumo(
        metodo=metodo,
        limiar=limiar,
        n=len(valores),
        limite_inferior=limite_inferior,
        limite_superior=limite_superior,
        outliers_inferiores=inferiores,
        outliers_superiores=superiores,
        indices=tuple(indices),
        valores=tuple(marcados),
        referencia=referencia,
    )


def iqr(
    valores: Sequence[Decimal | int | str | float], k: Decimal | float | str = Decimal("1.5")
) -> AnomaliaResumo:
    """Intervalo interquartil: limites ``q1 - k*iqr`` e ``q3 + k*iqr``.

    ``k`` é configurável (padrão 1,5). A sequência vazia devolve ``n=0`` sem
    limites nem marcações.
    """
    fator = _decimal(k)
    if fator < 0:
        raise ValueError(f"k do IQR não pode ser negativo: {fator}.")
    dados = _as_decimais(valores)
    if not dados:
        return AnomaliaResumo(
            metodo="iqr",
            limiar=fator,
            n=0,
            limite_inferior=None,
            limite_superior=None,
            outliers_inferiores=0,
            outliers_superiores=0,
            referencia={"k": fator},
        )
    q1 = quantile_linear(dados, Decimal("0.25"))
    q3 = quantile_linear(dados, Decimal("0.75"))
    assert q1 is not None and q3 is not None  # não vazio
    distancia = q3 - q1
    limite_inferior = q1 - fator * distancia
    limite_superior = q3 + fator * distancia
    return _resultado(
        metodo="iqr",
        limiar=fator,
        valores=dados,
        limite_inferior=limite_inferior,
        limite_superior=limite_superior,
        referencia={
            "q1": q1,
            "q3": q3,
            "iqr": distancia,
            "k": fator,
            "limite_inferior": limite_inferior,
            "limite_superior": limite_superior,
        },
    )


def zscore(
    valores: Sequence[Decimal | int | str | float],
    limiar: Decimal | float | str = Decimal(3),
) -> AnomaliaResumo:
    """Z-score com desvio-padrão **populacional** e limiar configurável.

    Marca ``|z| > limiar`` (estrito). Desvio zero não produz marcações.
    """
    corte = _decimal(limiar)
    if corte <= 0:
        raise ValueError(f"limiar do z-score deve ser positivo: {corte}.")
    dados = _as_decimais(valores)
    if not dados:
        return AnomaliaResumo(
            metodo="zscore",
            limiar=corte,
            n=0,
            limite_inferior=None,
            limite_superior=None,
            outliers_inferiores=0,
            outliers_superiores=0,
            referencia={"limiar": corte},
        )
    media = _media(dados)
    desvio = _desvio_populacional(dados, media)
    if desvio == 0:
        return _resultado(
            metodo="zscore",
            limiar=corte,
            valores=dados,
            limite_inferior=media,
            limite_superior=media,
            referencia={
                "media": media,
                "desvio_padrao": desvio,
                "limiar": corte,
                "limite_inferior": media,
                "limite_superior": media,
            },
        )
    limite_inferior = media - corte * desvio
    limite_superior = media + corte * desvio
    return _resultado(
        metodo="zscore",
        limiar=corte,
        valores=dados,
        limite_inferior=limite_inferior,
        limite_superior=limite_superior,
        referencia={
            "media": media,
            "desvio_padrao": desvio,
            "limiar": corte,
            "limite_inferior": limite_inferior,
            "limite_superior": limite_superior,
        },
    )


__all__ = ["AnomaliaResumo", "Metodo", "iqr", "quantile_linear", "zscore"]
