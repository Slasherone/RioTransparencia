"""Linha do tempo funcional derivada de registros observados (spec §9.11).

A fonte **não** traz admissão, exoneração ou situação funcional. Por isso a
linha do tempo aqui é estritamente observacional:

- cada competência é uma observação, não um evento de RH;
- ausência de registro entre duas observações vira ``lacuna`` e **nunca** é
  interpretada como desligamento;
- mudanças de unidade (``sigla_ua``) e de tipo de folha são comparações entre
  conjuntos de valores observados;
- variações remuneratórias usam a **soma bruta da matrícula na competência**
  (todos os registros/vínculos daquele mês), explicitamente agregada;
- múltiplos vínculos são sinalizados quando a matrícula aparece em mais de uma
  ``sigla_ua`` na mesma competência, sem consolidar nada.

Este módulo é puro: recebe agregações já calculadas pelo DuckDB e devolve
eventos determinísticos. Nenhum dado pessoal é lido aqui.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise

#: Tipos de evento expostos pela API. A interface traduz cada um deles.
TIPOS_EVENTO = (
    "primeira_observacao",
    "ultima_observacao",
    "mudanca_unidade",
    "mudanca_tipo_folha",
    "lacuna",
    "variacao_remuneratoria",
    "multiplos_vinculos",
)

_MESES_POR_ANO = 12


@dataclass(frozen=True)
class SerieCompetencia:
    """Agregação observada de uma matrícula em uma competência."""

    competencia: str
    valor_bruto: Decimal
    valor_liquido: Decimal
    registros: int
    unidades: tuple[str, ...] = ()
    tipos_folha: tuple[str, ...] = ()


@dataclass(frozen=True)
class EventoTimeline:
    """Evento observacional; campos nulos quando não se aplicam ao tipo."""

    tipo: str
    competencia: str
    valor_bruto: Decimal | None = None
    valor_liquido: Decimal | None = None
    registros: int = 0
    variacao_pct: float | None = None
    ausentes: tuple[str, ...] = ()
    unidades: tuple[str, ...] = ()
    tipos_folha: tuple[str, ...] = ()
    unidades_anteriores: tuple[str, ...] = ()
    unidades_atuais: tuple[str, ...] = ()
    tipos_folha_anteriores: tuple[str, ...] = ()
    tipos_folha_atuais: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResumoTimeline:
    """Contagens derivadas dos eventos (nunca conclusões funcionais)."""

    mudancas_unidade: int = 0
    mudancas_tipo_folha: int = 0
    lacunas: int = 0
    variacoes_acima_limiar: int = 0
    competencias_com_multiplos_vinculos: int = 0


def _partes(competencia: str) -> tuple[int, int]:
    """Valida ``AAAAMM`` e devolve ``(ano, mês)``."""
    texto = str(competencia or "")
    if len(texto) != 6 or not texto.isdigit():
        raise ValueError(f"competência inválida: {competencia!r}")
    ano, mes = int(texto[:4]), int(texto[4:])
    if not 1 <= mes <= _MESES_POR_ANO:
        raise ValueError(f"competência inválida: {competencia!r}")
    return ano, mes


def _indice(competencia: str) -> int:
    ano, mes = _partes(competencia)
    return ano * _MESES_POR_ANO + (mes - 1)


def _competencia(indice: int) -> str:
    ano, mes = divmod(indice, _MESES_POR_ANO)
    return f"{ano:04d}{mes + 1:02d}"


def meses_no_intervalo(inicio: str, fim: str) -> int:
    """Quantidade de meses entre ``inicio`` e ``fim``, inclusive."""
    delta = _indice(fim) - _indice(inicio)
    if delta < 0:
        raise ValueError("intervalo invertido")
    return delta + 1


def competencias_ausentes(anterior: str, atual: str) -> tuple[str, ...]:
    """Competências estritamente entre duas observações consecutivas."""
    inicio, fim = _indice(anterior), _indice(atual)
    if fim <= inicio:
        return ()
    return tuple(_competencia(indice) for indice in range(inicio + 1, fim))


def variacao_percentual(anterior: Decimal, atual: Decimal) -> float | None:
    """Variação percentual; ``None`` quando a base é zero (não se inventa %)."""
    if anterior == 0:
        return None
    return round(float((atual - anterior) / anterior) * 100, 2)


def _evento_observacao(tipo: str, item: SerieCompetencia) -> EventoTimeline:
    return EventoTimeline(
        tipo=tipo,
        competencia=item.competencia,
        valor_bruto=item.valor_bruto,
        valor_liquido=item.valor_liquido,
        registros=item.registros,
        unidades=tuple(sorted(item.unidades)),
        tipos_folha=tuple(sorted(item.tipos_folha)),
    )


def construir_eventos(
    series: list[SerieCompetencia] | tuple[SerieCompetencia, ...],
    limiar_variacao: Decimal | float,
) -> tuple[list[EventoTimeline], ResumoTimeline]:
    """Deriva eventos e resumo a partir de observações em ordem cronológica.

    ``limiar_variacao`` é um percentual absoluto (ex.: ``30`` para 30%). A
    comparação é feita contra a observação imediatamente anterior, mesmo que
    exista lacuna — a lacuna é reportada como evento separado.
    """
    limiar = abs(float(limiar_variacao))
    ordenadas = sorted(series, key=lambda item: _indice(item.competencia))
    if not ordenadas:
        return [], ResumoTimeline()
    for anterior, atual in pairwise(ordenadas):
        if anterior.competencia == atual.competencia:
            raise ValueError("competências duplicadas na linha do tempo")

    eventos: list[EventoTimeline] = []
    mudancas_unidade = 0
    mudancas_tipo = 0
    lacunas = 0
    variacoes = 0
    com_multiplos = 0

    for posicao, item in enumerate(ordenadas):
        anterior = ordenadas[posicao - 1] if posicao else None
        if anterior is None:
            eventos.append(_evento_observacao("primeira_observacao", item))
        else:
            ausentes = competencias_ausentes(anterior.competencia, item.competencia)
            if ausentes:
                lacunas += 1
                eventos.append(
                    EventoTimeline(
                        tipo="lacuna",
                        competencia=ausentes[0],
                        ausentes=ausentes,
                    )
                )

            unidades_anteriores = tuple(sorted(anterior.unidades))
            unidades_atuais = tuple(sorted(item.unidades))
            if unidades_anteriores != unidades_atuais:
                mudancas_unidade += 1
                eventos.append(
                    EventoTimeline(
                        tipo="mudanca_unidade",
                        competencia=item.competencia,
                        valor_bruto=item.valor_bruto,
                        valor_liquido=item.valor_liquido,
                        registros=item.registros,
                        unidades=unidades_atuais,
                        tipos_folha=tuple(sorted(item.tipos_folha)),
                        unidades_anteriores=unidades_anteriores,
                        unidades_atuais=unidades_atuais,
                    )
                )

            tipos_anteriores = tuple(sorted(anterior.tipos_folha))
            tipos_atuais = tuple(sorted(item.tipos_folha))
            if tipos_anteriores != tipos_atuais:
                mudancas_tipo += 1
                eventos.append(
                    EventoTimeline(
                        tipo="mudanca_tipo_folha",
                        competencia=item.competencia,
                        valor_bruto=item.valor_bruto,
                        valor_liquido=item.valor_liquido,
                        registros=item.registros,
                        unidades=unidades_atuais,
                        tipos_folha=tipos_atuais,
                        tipos_folha_anteriores=tipos_anteriores,
                        tipos_folha_atuais=tipos_atuais,
                    )
                )

            variacao = variacao_percentual(anterior.valor_bruto, item.valor_bruto)
            if variacao is not None and abs(variacao) >= limiar:
                variacoes += 1
                eventos.append(
                    EventoTimeline(
                        tipo="variacao_remuneratoria",
                        competencia=item.competencia,
                        valor_bruto=item.valor_bruto,
                        valor_liquido=item.valor_liquido,
                        registros=item.registros,
                        variacao_pct=variacao,
                        unidades=unidades_atuais,
                        tipos_folha=tipos_atuais,
                    )
                )

            if len(unidades_atuais) >= 2 and len(unidades_anteriores) < 2:
                eventos.append(
                    EventoTimeline(
                        tipo="multiplos_vinculos",
                        competencia=item.competencia,
                        valor_bruto=item.valor_bruto,
                        valor_liquido=item.valor_liquido,
                        registros=item.registros,
                        unidades=unidades_atuais,
                        tipos_folha=tipos_atuais,
                    )
                )
        if len(item.unidades) >= 2:
            com_multiplos += 1
            if anterior is None:
                eventos.append(
                    EventoTimeline(
                        tipo="multiplos_vinculos",
                        competencia=item.competencia,
                        valor_bruto=item.valor_bruto,
                        valor_liquido=item.valor_liquido,
                        registros=item.registros,
                        unidades=tuple(sorted(item.unidades)),
                        tipos_folha=tuple(sorted(item.tipos_folha)),
                    )
                )

    eventos.append(_evento_observacao("ultima_observacao", ordenadas[-1]))
    resumo = ResumoTimeline(
        mudancas_unidade=mudancas_unidade,
        mudancas_tipo_folha=mudancas_tipo,
        lacunas=lacunas,
        variacoes_acima_limiar=variacoes,
        competencias_com_multiplos_vinculos=com_multiplos,
    )
    return eventos, resumo


def resumo_janela(series: list[SerieCompetencia] | tuple[SerieCompetencia, ...]) -> dict:
    """Primeira/última observação, meses no intervalo e meses ausentes."""
    if not series:
        return {
            "primeira": None,
            "ultima": None,
            "competencias_observadas": 0,
            "meses_no_intervalo": 0,
            "meses_ausentes": 0,
        }
    ordenadas = sorted(series, key=lambda item: _indice(item.competencia))
    primeira, ultima = ordenadas[0].competencia, ordenadas[-1].competencia
    total = meses_no_intervalo(primeira, ultima)
    observadas = len({item.competencia for item in ordenadas})
    return {
        "primeira": primeira,
        "ultima": ultima,
        "competencias_observadas": observadas,
        "meses_no_intervalo": total,
        "meses_ausentes": max(total - observadas, 0),
    }


__all__ = [
    "TIPOS_EVENTO",
    "EventoTimeline",
    "ResumoTimeline",
    "SerieCompetencia",
    "competencias_ausentes",
    "construir_eventos",
    "meses_no_intervalo",
    "resumo_janela",
    "variacao_percentual",
]
