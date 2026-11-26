"""Mapeamento versionado de `SIGLA_UA` para órgão/área.

`SIGLA_UA` **não usa o vocabulário do SICI** (ver `docs/REFERENCIAS_EXTERNAS.md` §4):
é um caminho de unidade administrativa do sistema de folha, com 226 prefixos e
9.139 unidades, sem dicionário público. O mapeamento abaixo é **nosso**, versionado
e por prefixo, com confiança explícita.

Regras de honestidade (D053):
- `confianca="alta"` só quando o próprio rótulo nomeia o órgão (`SMS`, `COMLURB`,
  `FUNPREVI (SME)`) ou quando a árvore pública de UAs/SICI confirma a sigla.
- `confianca="media"` quando a sigla do CSV difere da oficial (`FP` → FPJ, `PG` → PGM).
- `inferida=True` apenas para `E` (rede escolar) e `S` (rede de saúde): a área é
  plausível e o volume é compatível, mas **nenhum documento define as letras**.
- Prefixo sem evidência fica `area="Não classificado"`, nunca um palpite.

O mapeamento mede **lotação em UA**, não força de trabalho do órgão: um hospital
pode aparecer como UA da SMS e da RioSaúde ao mesmo tempo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

MAPEAMENTO_VERSION = "1"

AREAS = ("Saúde", "Educação", "Administração", "Outros", "Não classificado")


@dataclass(frozen=True)
class Orgao:
    """Órgão atribuído a um prefixo de `SIGLA_UA`."""

    id: str
    nome: str
    area: str
    confianca: str  # alta | media | baixa
    inferida: bool
    base: str


@dataclass(frozen=True)
class Mapeamento:
    """Resultado do mapeamento de uma `SIGLA_UA`."""

    prefixo: str
    orgao: Orgao
    mapeado: bool

    @property
    def area(self) -> str:
        return self.orgao.area

    @property
    def orgao_id(self) -> str:
        return self.orgao.id


_NAO_CLASSIFICADO = "Não classificado"


def _orgao(
    orgao_id: str,
    nome: str,
    area: str,
    confianca: str,
    base: str,
    *,
    inferida: bool = False,
) -> Orgao:
    return Orgao(
        id=orgao_id,
        nome=nome,
        area=area,
        confianca=confianca,
        inferida=inferida,
        base=base,
    )


#: Prefixos explícitos (comparação exata do primeiro token).
PREFIXOS: dict[str, Orgao] = {
    # Saúde
    "SMS": _orgao("SMS", "Secretaria Municipal de Saúde", "Saúde", "alta",
                  "o próprio prefixo nomeia a secretaria"),
    "RS": _orgao("RIOSAUDE", "RioSaúde", "Saúde", "alta",
                 "árvore pública de UAs (RS/PRE/NG-HMRG) + SICI 1851"),
    # Educação
    # (a secretaria aparece via FUNPREVI (SME) e pela inferência de E)
    # Administração / controle / empresas
    "GM": _orgao("GMRIO", "Guarda Municipal do Rio de Janeiro", "Administração", "alta",
                 "árvore pública de UAs (GM/IG/...) + SICI 3931"),
    "PG": _orgao("PGM", "Procuradoria Geral do Município", "Administração", "media",
                 "SICI 2200 (PGM); a sigla do CSV é PG"),
    "SUB": _orgao("SUB", "Coordenadorias Especiais (Subprefeituras)", "Administração",
                  "media", "Decreto Rio 48.610/2021, alterado pelo 58.077/2026"),
    "PCRJ": _orgao("PCRJ", "Prefeitura (sem órgão específico)", "Administração", "media",
                   "rótulo PCRJ, sem detalhamento de órgão no arquivo"),
    "PREVI-RIO": _orgao("PREVIRIO", "PREVI-RIO", "Administração", "alta",
                        "nome = sigla; SICI 1431"),
    "IPLANRIO": _orgao("IPLANRIO", "IplanRio", "Administração", "alta",
                       "nome = sigla; SICI 1153"),
    # Outros (empresas e fundações)
    "COMLURB": _orgao("COMLURB", "Companhia Municipal de Limpeza Urbana", "Outros", "alta",
                      "nome = sigla; SICI 4351"),
    "CET-RIO": _orgao("CETRIO", "CET-RIO", "Outros", "alta", "nome = sigla; SICI 2951"),
    "RIOLUZ": _orgao("RIOLUZ", "Rioluz", "Outros", "alta", "nome = sigla; SICI 1552"),
    "RIOTUR": _orgao("RIOTUR", "Riotur", "Outros", "alta", "nome = sigla; SICI 3351"),
    "RIOCENTRO": _orgao("RIOCENTRO", "Riocentro", "Outros", "alta", "nome = sigla"),
    "MULTIRIO": _orgao("MULTIRIO", "MultiRio", "Outros", "alta", "nome = sigla"),
    "RIO-URBE": _orgao("RIOURBE", "Rio-Urbe", "Outros", "alta",
                       "nome = sigla; SICI 1551"),
    "FPJ": _orgao("FPJ", "Fundação Parques e Jardins", "Outros", "alta",
                  "nome = sigla; SICI 2441"),
    "FP": _orgao("FPJ", "Fundação Parques e Jardins", "Outros", "media",
                 "SICI 2441 (FPJ); a sigla do CSV é FP"),
    # Inferências — área plausível, sigla não documentada
    "E": _orgao("REDE-ESCOLAR", "Rede escolar (SME)", "Educação", "baixa",
                "inferência: 2.023 unidades, forma compatível com a rede escolar",
                inferida=True),
    "S": _orgao("REDE-SAUDE", "Rede de saúde (SMS)", "Saúde", "baixa",
                "inferência: 1.478 unidades, forma compatível com a rede de saúde",
                inferida=True),
}

#: Siglas internas de `FUNPREVI (SIGLA)` com expansão documentada.
_FUNPREVI_SIGLAS: dict[str, tuple[str, str, str]] = {
    # sigla: (id do órgão, nome, área)
    "SME": ("SME", "Secretaria Municipal de Educação", "Educação"),
    "SMS": ("SMS", "Secretaria Municipal de Saúde", "Saúde"),
    "SMF": ("SMF", "Secretaria Municipal de Fazenda", "Administração"),
    "SMC": ("SMC", "Secretaria Municipal de Cultura", "Outros"),
    "SMA": ("SMA", "Secretaria Municipal de Meio Ambiente", "Outros"),
    "PGM": ("PGM", "Procuradoria Geral do Município", "Administração"),
    "CGM": ("CGM", "Controladoria Geral do Município", "Administração"),
    "CMRJ": ("CMRJ", "Câmara Municipal do Rio de Janeiro", "Administração"),
    "TCMRJ": ("TCMRJ", "Tribunal de Contas do Município", "Administração"),
    "GBP": ("GBP", "Gabinete do Prefeito", "Administração"),
    "GMRIO": ("GMRIO", "Guarda Municipal do Rio de Janeiro", "Administração"),
    "PREVI RIO": ("PREVIRIO", "PREVI-RIO", "Administração"),
}

_FUNPREVI_RE = re.compile(r"^FUNPREVI\s*\((?P<sigla>[^)]+)\)$", re.IGNORECASE)

_NAO_MAPEADO = _orgao(
    "NAO-MAPEADO", "Não mapeado", _NAO_CLASSIFICADO, "baixa",
    "prefixo sem correspondência documentada (D053)",
)


def prefixo_de(sigla_ua: str) -> str:
    """Primeiro token do caminho de UA (antes da primeira barra)."""
    return str(sigla_ua or "").split("/")[0].strip()


def mapear(sigla_ua: str) -> Mapeamento:
    """Mapeia uma `SIGLA_UA` para órgão/área, com confiança explícita."""
    prefixo = prefixo_de(sigla_ua)
    direto = PREFIXOS.get(prefixo)
    if direto is not None:
        return Mapeamento(prefixo=prefixo, orgao=direto, mapeado=True)

    casado = _FUNPREVI_RE.match(prefixo)
    if casado:
        sigla = casado.group("sigla").strip().upper()
        conhecido = _FUNPREVI_SIGLAS.get(sigla)
        if conhecido is not None:
            orgao_id, nome, area = conhecido
            return Mapeamento(
                prefixo=prefixo,
                orgao=_orgao(
                    orgao_id,
                    nome,
                    area,
                    "alta",
                    f"o rótulo FUNPREVI ({sigla}) nomeia o órgão",
                ),
                mapeado=True,
            )
        return Mapeamento(
            prefixo=prefixo,
            orgao=_orgao(
                f"FUNPREVI-{sigla}",
                f"FUNPREVI ({sigla})",
                _NAO_CLASSIFICADO,
                "baixa",
                "sigla do rótulo sem expansão documentada",
            ),
            mapeado=False,
        )

    return Mapeamento(prefixo=prefixo, orgao=_NAO_MAPEADO, mapeado=False)


__all__ = [
    "AREAS",
    "MAPEAMENTO_VERSION",
    "PREFIXOS",
    "Mapeamento",
    "Orgao",
    "mapear",
    "prefixo_de",
]
