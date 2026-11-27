"""Série oficial do IPCA para correção monetária opcional (spec §7.1).

Fonte: IBGE/SIDRA, tabela 1737, variável 2266 ("IPCA - Número-índice", base
dez/1993 = 100). A variável 63 (variação percentual) **não** serve como índice.

Regras:

- a coleta é explícita e separada da coleta da folha; o sistema funciona
  normalmente sem a série (análises nominais são o padrão);
- a série é gravada em ``data/metadata/ipca/serie.json`` com fonte, URL, data
  de obtenção, período e SHA-256 do conteúdo — nenhum dado pessoal;
- a correção é ``índice(mês de referência) / índice(competência)`` e nunca
  altera os valores oficiais: só produz uma leitura deflacionada identificada;
- falha de rede ou série incompleta viram ausência declarada, não erro fatal
  para as rotas analíticas.
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import requests

from riotransparencia.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

SERIE_ID = "sidra_1737_var2266"
FONTE = "IBGE/SIDRA tabela 1737, variável 2266 (IPCA - número-índice)"
URL = (
    "https://servicodados.ibge.gov.br/api/v3/agregados/1737/"
    "periodos/-240/variaveis/2266?localidades=N1[all]"
)
TIMEOUT_SECONDS = 30
_FATOR_QUANTUM = Decimal("0.000000000001")
_MONEY_QUANTUM = Decimal("0.01")


class IpcaIndisponivel(RuntimeError):
    """Série ausente, incompleta ou inválida para a correção solicitada."""


@dataclass(frozen=True)
class IpcaSerie:
    """Série carregada, pronta para cálculo de fator."""

    id: str
    fonte: str
    url: str
    obtido_em: str
    sha256: str
    serie: dict[str, Decimal]

    @property
    def primeiro(self) -> str:
        return min(self.serie)

    @property
    def ultimo(self) -> str:
        return max(self.serie)


def _validar_competencia(competencia: str) -> str:
    texto = str(competencia or "")
    if len(texto) != 6 or not texto.isdigit() or not 1 <= int(texto[4:]) <= 12:
        raise ValueError(f"competência inválida: {competencia!r}")
    return texto


def _hash_serie(serie: dict[str, Decimal]) -> str:
    canonico = json.dumps(
        {chave: str(valor) for chave, valor in sorted(serie.items())},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _parse_payload(payload: Any) -> dict[str, Decimal]:
    """Extrai a série mensal do payload da API do SIDRA."""
    if not isinstance(payload, list) or not payload:
        raise IpcaIndisponivel("payload do IPCA vazio ou em formato inesperado")
    item = next((x for x in payload if str(x.get("id")) == "2266"), None)
    if not isinstance(item, dict):
        raise IpcaIndisponivel("variável 2266 não encontrada no payload do IPCA")
    resultados = item.get("resultados")
    if not isinstance(resultados, list) or not resultados:
        raise IpcaIndisponivel("resultados do IPCA ausentes")
    series = resultados[0].get("series")
    if not isinstance(series, list) or not series:
        raise IpcaIndisponivel("série do IPCA ausente")
    bruto = series[0].get("serie")
    if not isinstance(bruto, dict):
        raise IpcaIndisponivel("valores mensais do IPCA ausentes")

    serie: dict[str, Decimal] = {}
    ignorados = 0
    for competencia, valor in bruto.items():
        try:
            chave = _validar_competencia(str(competencia))
        except ValueError:
            ignorados += 1
            continue
        texto = str(valor).strip()
        if texto in {"", "-", "...", "null", "None", "NA"}:
            ignorados += 1
            continue
        try:
            numero = Decimal(texto)
        except InvalidOperation:
            ignorados += 1
            continue
        if not numero.is_finite() or numero <= 0:
            ignorados += 1
            continue
        serie[chave] = numero
    if ignorados:
        logger.warning("Série do IPCA: %d período(s) ignorado(s) por valor inválido.", ignorados)
    if not serie:
        raise IpcaIndisponivel("série do IPCA sem competências válidas")
    return serie


def caminho_serie(settings: Settings) -> Path:
    return settings.metadata_dir / "ipca" / "serie.json"


def salvar(settings: Settings, serie: dict[str, Decimal], *, obtido_em: str | None = None) -> dict:
    """Grava a série de forma atômica e devolve apenas metadados agregados."""
    if not serie:
        raise IpcaIndisponivel("não é possível salvar série vazia")
    destino = caminho_serie(settings)
    destino.parent.mkdir(parents=True, exist_ok=True)
    metadados = {
        "id": SERIE_ID,
        "fonte": FONTE,
        "url": URL,
        "obtido_em": obtido_em or datetime.now(UTC).isoformat(),
        "sha256": _hash_serie(serie),
        "periodo": {"primeiro": min(serie), "ultimo": max(serie)},
        "serie": {chave: str(valor) for chave, valor in sorted(serie.items())},
    }
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(
        json.dumps(metadados, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporario.replace(destino)
    logger.info(
        "Série IPCA salva: %s competências (%s a %s).",
        len(serie),
        min(serie),
        max(serie),
    )
    return {
        "id": SERIE_ID,
        "primeiro": min(serie),
        "ultimo": max(serie),
        "competencias": len(serie),
        "sha256": metadados["sha256"],
        "obtido_em": metadados["obtido_em"],
        "caminho": str(destino),
    }


def carregar(settings: Settings | None = None) -> IpcaSerie | None:
    """Lê a série local; ``None`` quando ausente ou inválida (sem exceção)."""
    settings = settings or get_settings()
    caminho = caminho_serie(settings)
    if not caminho.exists():
        return None
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        bruto = dados.get("serie")
        if not isinstance(bruto, dict):
            raise TypeError("campo serie ausente")
        serie = {
            _validar_competencia(str(chave)): Decimal(str(valor))
            for chave, valor in bruto.items()
        }
        if not serie or any(not valor.is_finite() or valor <= 0 for valor in serie.values()):
            raise ValueError("série inválida")
        hash_calculado = _hash_serie(serie)
        hash_salvo = str(dados.get("sha256", "")).strip()
        if not hash_salvo or hash_salvo != hash_calculado:
            raise ValueError("hash da série não confere")
        return IpcaSerie(
            id=str(dados.get("id", SERIE_ID)),
            fonte=str(dados.get("fonte", FONTE)),
            url=str(dados.get("url", URL)),
            obtido_em=str(dados.get("obtido_em", "")),
            sha256=hash_calculado,
            serie=serie,
        )
    except (OSError, ValueError, InvalidOperation, TypeError) as exc:
        logger.warning("Série IPCA local inválida (%s); correção indisponível.", type(exc).__name__)
        return None


def _baixar(session: requests.Session | None = None) -> dict[str, Decimal]:
    """Baixa a série do domínio oficial; nenhum dado do projeto é enviado."""
    cliente = session or requests.Session()
    try:
        resposta = cliente.get(
            URL,
            timeout=TIMEOUT_SECONDS,
            headers={"Accept": "application/json"},
        )
    except requests.RequestException as exc:
        raise IpcaIndisponivel("falha de rede ao consultar a série do IPCA") from exc
    if resposta.status_code != 200:
        raise IpcaIndisponivel(f"API do IBGE respondeu HTTP {resposta.status_code}")
    try:
        payload = resposta.json()
    except ValueError as exc:
        raise IpcaIndisponivel("resposta do IBGE não é JSON válido") from exc
    return _parse_payload(payload)


def atualizar(
    settings: Settings | None = None, *, session: requests.Session | None = None
) -> dict:
    """Baixa e grava a série; devolve metadados agregados."""
    settings = settings or get_settings()
    serie = _baixar(session)
    return salvar(settings, serie)


def fator(serie: IpcaSerie, competencia: str, referencia: str) -> Decimal:
    """Fator ``índice(referência) / índice(competência)`` com 8 casas."""
    competencia = _validar_competencia(competencia)
    referencia = _validar_competencia(referencia)
    if competencia not in serie.serie or referencia not in serie.serie:
        raise IpcaIndisponivel("competência fora da série do IPCA")
    return (serie.serie[referencia] / serie.serie[competencia]).quantize(
        _FATOR_QUANTUM, rounding=ROUND_HALF_UP
    )


def deflacionar(valor: Decimal | str | float, fator_correcao: Decimal) -> Decimal:
    """Aplica o fator sem tocar no valor original; arredonda em centavos."""
    return (Decimal(str(valor)) * fator_correcao).quantize(
        _MONEY_QUANTUM, rounding=ROUND_HALF_UP
    )


def _status(settings: Settings) -> dict:
    serie = carregar(settings)
    if serie is None:
        return {"disponivel": False, "id": SERIE_ID, "fonte": FONTE, "url": URL}
    return {
        "disponivel": True,
        "id": serie.id,
        "fonte": serie.fonte,
        "url": serie.url,
        "obtido_em": serie.obtido_em,
        "sha256": serie.sha256,
        "periodo": {"primeiro": serie.primeiro, "ultimo": serie.ultimo},
        "competencias": len(serie.serie),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI: ``python -m riotransparencia.analytics.ipca atualizar|status``."""
    argumentos = list(sys.argv[1:] if argv is None else argv)
    comando = argumentos[0] if argumentos else "status"
    settings = get_settings()
    if comando == "status":
        print(json.dumps(_status(settings), ensure_ascii=False, indent=2))
        return 0
    if comando == "atualizar":
        try:
            resultado = atualizar(settings)
        except IpcaIndisponivel as exc:
            print(f"Falha ao atualizar a série do IPCA: {exc}", file=sys.stderr)
            return 1
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return 0
    print("Uso: python -m riotransparencia.analytics.ipca [atualizar|status]", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover - execução via CLI
    raise SystemExit(main())


__all__ = [
    "FONTE",
    "SERIE_ID",
    "URL",
    "IpcaIndisponivel",
    "IpcaSerie",
    "atualizar",
    "caminho_serie",
    "carregar",
    "deflacionar",
    "fator",
    "main",
    "salvar",
]
