"""Teto constitucional municipal: tabela de vigência do subsídio do Prefeito.

Fundamento: CF/1988 art. 37, XI (redação da EC 41/2003) e EC 41/2003 art. 8º —
nos Municípios, o limite remuneratório é o **subsídio do Prefeito**, não o do
desembargador e não diretamente o do STF. A tabela abaixo reproduz
``docs/REFERENCIAS_EXTERNAS.md`` §2 e a decisão D042.

A tabela é **versionada** (:data:`TABELA_ID` / :data:`TABELA_VERSAO`): qualquer
valor novo ou correção de vigência exige uma nova versão, nunca a redefinição
silenciosa de uma linha existente. Ela é código imutável em runtime, não uma
tabela de banco — a API consulta esta função e declara a versão no envelope.

Regra de aplicação — **último dia da competência**
---------------------------------------------------
A fonte publica apenas a competência (mês), nunca a data do pagamento. Para um
mês em que a norma muda no meio, usar o valor vigente no último dia é uma regra
explícita, não um fato da fonte:

- competência ``202312`` (último dia 2023-12-31) usa R$ 33.828,87, embora os
  pagamentos feitos até 2023-12-12 estivessem sob R$ 31.914,03;
- competência ``202401`` (último dia 2024-01-31) continua em R$ 33.828,87;
- ``202402`` (último dia 2024-02-29) passa a R$ 35.743,71.

A ambiguidade é inerente ao grão da fonte e fica registrada no envelope das
rotas que usam esta tabela. A classificação derivada é **indicativa**: não se
sabe quais parcelas a fonte considerou no teto.

Valores de 2026
---------------
Não foi localizada norma nova que reajuste o subsídio a partir de 2026. O valor
de R$ 37.658,61 é **presumido** para competências de 2026
(``valor_presumido=True``) e deve ser lido como hipótese operacional, nunca como
direito vigente confirmado.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

TABELA_ID = "teto_municipal"
TABELA_VERSAO = 1

_RE_COMPETENCIA = re.compile(r"^(\d{4})(0[1-9]|1[0-2])$")


@dataclass(frozen=True)
class VigenciaTeto:
    """Uma linha da tabela de vigência do subsídio do Prefeito."""

    inicio: date
    fim: date | None
    valor: Decimal
    norma: str
    confianca: str
    fundamento: str
    #: Data a partir da qual o valor passa a ser **presumido** (sem norma nova).
    presumido_a_partir_de: date | None = None

    def contem(self, referencia: date) -> bool:
        """``True`` se ``referencia`` está no intervalo fechado da vigência."""
        return self.inicio <= referencia and (self.fim is None or referencia <= self.fim)


#: Tabela versionada, em ordem crescente de ``inicio``. Ver D042 e
#: ``docs/REFERENCIAS_EXTERNAS.md`` §2.
VIGENCIAS: tuple[VigenciaTeto, ...] = (
    VigenciaTeto(
        inicio=date(2004, 1, 1),
        fim=date(2023, 12, 12),
        valor=Decimal("31914.03"),
        norma="Lei 3.881/2004",
        confianca="media_alta",
        fundamento=(
            "81,22% do subsídio do STF de R$ 39.293,32 (Lei 13.752/2018); "
            "CF art. 37, XI (redação da EC 41/2003)."
        ),
    ),
    VigenciaTeto(
        inicio=date(2023, 12, 13),
        fim=date(2024, 1, 31),
        valor=Decimal("33828.87"),
        norma="Lei 8.227/2023",
        confianca="media",
        fundamento=(
            "Subsídio do Prefeito fixado pela Lei 8.227/2023; texto integral não "
            "obtido em fonte primária (valores corroborados por TCMRio e imprensa)."
        ),
    ),
    VigenciaTeto(
        inicio=date(2024, 2, 1),
        fim=date(2025, 1, 31),
        valor=Decimal("35743.71"),
        norma="Lei 8.227/2023",
        confianca="media",
        fundamento=(
            "Subsídio do Prefeito fixado pela Lei 8.227/2023; texto integral não "
            "obtido em fonte primária (valores corroborados por TCMRio e imprensa)."
        ),
    ),
    VigenciaTeto(
        inicio=date(2025, 2, 1),
        fim=None,
        valor=Decimal("37658.61"),
        norma="Lei 8.227/2023",
        confianca="media",
        fundamento=(
            "Subsídio do Prefeito fixado pela Lei 8.227/2023. Para 2026 não foi "
            "localizada norma nova: o valor é presumido."
        ),
        presumido_a_partir_de=date(2026, 1, 1),
    ),
)


@dataclass(frozen=True)
class TetoVigente:
    """Resultado de :func:`teto_para`: valor aplicável a uma competência."""

    competencia: str
    #: Último dia da competência, usado como data de referência da vigência.
    referencia: date
    valor: Decimal
    vigencia: VigenciaTeto
    valor_presumido: bool

    @property
    def vigencia_inicio(self) -> date:
        return self.vigencia.inicio

    @property
    def vigencia_fim(self) -> date | None:
        return self.vigencia.fim

    @property
    def norma(self) -> str:
        return self.vigencia.norma

    @property
    def confianca(self) -> str:
        return self.vigencia.confianca


def _ultimo_dia(competencia: str) -> date:
    casamento = _RE_COMPETENCIA.match(competencia)
    if casamento is None:
        raise ValueError(
            f"competência inválida: {competencia!r} (esperado AAAAMM com mês 01–12)."
        )
    ano = int(casamento.group(1))
    mes = int(casamento.group(2))
    return date(ano, mes, calendar.monthrange(ano, mes)[1])


def teto_para(competencia: str | int) -> TetoVigente:
    """Devolve o teto municipal vigente no **último dia** da competência.

    Parâmetros
    ----------
    competencia:
        ``AAAAMM`` (texto ou inteiro). O valor não é truncado nem interpretado
        como data: a regra usa o último dia do mês.

    Raises
    ------
    ValueError
        Se a competência não estiver no formato ``AAAAMM`` ou for anterior ao
        início da tabela (2004-01-01), quando não há valor documentado.

    Notes
    -----
    A regra do último dia é explícita: em meses com mudança de vigência
    (``202312`` e ``202402``) todos os registros da competência recebem o valor
    mais novo, porque a fonte não informa a data do pagamento. Ver o docstring
    do módulo.
    """
    texto = str(competencia).strip()
    referencia = _ultimo_dia(texto)

    vigencia: VigenciaTeto | None = None
    for candidata in VIGENCIAS:
        if candidata.inicio <= referencia:
            vigencia = candidata
        else:
            break
    if vigencia is None:
        raise ValueError(
            f"competência {texto} anterior ao início da tabela de teto "
            f"({VIGENCIAS[0].inicio.isoformat()})."
        )

    presumido = (
        vigencia.presumido_a_partir_de is not None
        and referencia >= vigencia.presumido_a_partir_de
    )
    return TetoVigente(
        competencia=texto,
        referencia=referencia,
        valor=vigencia.valor,
        vigencia=vigencia,
        valor_presumido=presumido,
    )


__all__ = [
    "TABELA_ID",
    "TABELA_VERSAO",
    "VIGENCIAS",
    "TetoVigente",
    "VigenciaTeto",
    "teto_para",
]
