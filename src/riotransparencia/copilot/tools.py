"""Ferramentas controladas do Rio Copilot.

Regras de segurança:

- somente leitura e somente agregados;
- nenhuma ferramenta expõe ``nome``, ``matrícula`` ou valor individual;
- nenhuma ferramenta aceita SQL livre;
- o modelo escolhe a ferramenta, mas o backend calcula o resultado;
- listas grandes são truncadas para não inflar o contexto do modelo.

As ferramentas reaproveitam os serviços analíticos já existentes. Não há
cálculo financeiro no prompt nem no modelo.
"""

from __future__ import annotations

import logging
from typing import Any

from riotransparencia.analytics import indicators
from riotransparencia.api.errors import ParametroInvalido, ServicoIndisponivel
from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.api.services.monitoramento import MonitoramentoService
from riotransparencia.api.services.qualidade import QualidadeService

logger = logging.getLogger(__name__)

#: Chaves que nunca podem sair de uma ferramenta (comparação exata, sem substring).
_CHAVES_PESSOAIS = {
    "nome",
    "matricula",
    "cpf",
    "cnpj",
    "rg",
    "contracheque",
    "valor",
    "valores",
}

MAX_PONTOS_SERIE = 24
MAX_ORGAOS = 15
MAX_INDICADORES = 30


def _schema(
    properties: dict[str, Any], required: list[str] | None = None
) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


_COMPETENCIA = {
    "type": "string",
    "pattern": "^[0-9]{6}$",
    "description": "Competência no formato AAAAMM.",
}
_CONJUNTO = {
    "type": "string",
    "description": "Conjunto versionado, ex.: folha_mensal@1 (padrão) ou complementos@1.",
}
_AREA = {
    "type": "string",
    "description": "Recorte opcional: Saúde, Educação, Administração, Outros ou Não classificado.",
}

TOOL_SPECS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "resumo_folha",
            "description": (
                "Agregados de uma competência: registros, matrículas distintas, somas "
                "bruta/líquida, média, mediana, percentis e flags. Nunca retorna nomes."
            ),
            "parameters": _schema(
                {"competencia": _COMPETENCIA, "conjunto": _CONJUNTO, "area": _AREA},
                ["competencia"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "serie_folha",
            "description": (
                "Série mensal de uma métrica no período. Métricas: registros, "
                "soma_bruto, soma_liquido, media_bruta, mediana_bruta."
            ),
            "parameters": _schema(
                {
                    "conjunto": _CONJUNTO,
                    "metrica": {
                        "type": "string",
                        "enum": [
                            "registros",
                            "soma_bruto",
                            "soma_liquido",
                            "media_bruta",
                            "mediana_bruta",
                        ],
                    },
                    "de": _COMPETENCIA,
                    "ate": _COMPETENCIA,
                    "area": _AREA,
                    "precos": {"type": "string", "enum": ["nominal", "real"]},
                    "referencia": _COMPETENCIA,
                },
                ["metrica"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "orgaos_resumo",
            "description": (
                "Agregado por órgão/área do mapeamento versionado, com cobertura e "
                "sinalização de classificação inferida. Sem dados individuais."
            ),
            "parameters": _schema(
                {"competencia": _COMPETENCIA, "conjunto": _CONJUNTO},
                ["competencia"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "anomalias_resumo",
            "description": (
                "Contagem de outliers por IQR ou z-score, com referência e taxa. "
                "Outlier não é irregularidade."
            ),
            "parameters": _schema(
                {
                    "competencia": _COMPETENCIA,
                    "conjunto": _CONJUNTO,
                    "metodo": {"type": "string", "enum": ["iqr", "zscore"]},
                    "limiar": {"type": "number", "minimum": 0.1, "maximum": 10},
                },
                ["competencia"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "teto_resumo",
            "description": (
                "Classificação indicativa em relação ao teto constitucional por "
                "vigência, com contagens agregadas. Nunca é conclusão jurídica."
            ),
            "parameters": _schema(
                {"competencia": _COMPETENCIA, "conjunto": _CONJUNTO},
                ["competencia"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "concentracao_resumo",
            "description": (
                "Participação dos maiores registros, Gini e curva de Lorenz. A "
                "unidade é o registro de pagamento, não a pessoa."
            ),
            "parameters": _schema(
                {"competencia": _COMPETENCIA, "conjunto": _CONJUNTO},
                ["competencia"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "composicao_resumo",
            "description": (
                "Composição bruta: bruto, descontos e líquido no recorte. A fonte "
                "não fornece rubricas individuais."
            ),
            "parameters": _schema({"competencia": _COMPETENCIA}, ["competencia"]),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "qualidade_indicadores",
            "description": (
                "Indicadores de qualidade avaliados: integridade, completude, "
                "unicidade, consistência, atualidade, schema e cobertura."
            ),
            "parameters": _schema({}),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fonte_status",
            "description": (
                "Saúde da fonte: competências presentes, lacunas, falhas de coleta/ETL "
                "e problemas de integridade."
            ),
            "parameters": _schema({}),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "listar_indicadores",
            "description": "Lista o registro versionado de indicadores (metadados).",
            "parameters": _schema({}),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "obter_indicador",
            "description": "Metodologia completa de um indicador pelo id ou id@versao.",
            "parameters": _schema(
                {"id": {"type": "string", "description": "Ex.: base.resumo ou base.resumo@1"}},
                ["id"],
            ),
        },
    },
]

_NOMES_PERMITIDOS = {spec["function"]["name"] for spec in TOOL_SPECS}


def _sem_dados_pessoais(valor: Any) -> Any:
    """Remove recursivamente chaves de dado pessoal (rede de segurança)."""
    if isinstance(valor, dict):
        return {
            chave: _sem_dados_pessoais(item)
            for chave, item in valor.items()
            if str(chave).lower() not in _CHAVES_PESSOAIS
        }
    if isinstance(valor, list):
        return [_sem_dados_pessoais(item) for item in valor]
    return valor


class ToolExecutor:
    """Executa a ferramenta escolhida pelo modelo, sempre em modo agregado."""

    def __init__(
        self,
        settings,
        analytics: AnalyticsService,
        qualidade: QualidadeService,
        monitoramento: MonitoramentoService,
        metadata: MetadataService,
    ) -> None:
        self._settings = settings
        self._analytics = analytics
        self._qualidade = qualidade
        self._monitoramento = monitoramento
        self._metadata = metadata

    def executar(
        self,
        nome: str,
        argumentos: dict[str, Any] | None,
        contexto: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if nome not in _NOMES_PERMITIDOS:
            raise ParametroInvalido(f"ferramenta não permitida: {nome}", campo="ferramenta")
        args = argumentos if isinstance(argumentos, dict) else {}
        ctx = contexto if isinstance(contexto, dict) else {}
        try:
            resultado = self._dispatch(nome, args, ctx)
        except (ParametroInvalido, ServicoIndisponivel) as exc:
            return {
                "ferramenta": nome,
                "ok": False,
                "erro": getattr(exc, "detalhe", str(exc)),
            }
        except Exception as exc:  # noqa: BLE001 — o modelo recebe uma explicação curta
            logger.info("Ferramenta %s falhou (%s).", nome, type(exc).__name__)
            return {
                "ferramenta": nome,
                "ok": False,
                "erro": "a consulta não pôde ser concluída; verifique os parâmetros e a base publicada.",
            }
        return {"ferramenta": nome, "ok": True, "dados": _sem_dados_pessoais(resultado)}

    # -- dispatch ---------------------------------------------------------
    def _dispatch(
        self, nome: str, args: dict[str, Any], ctx: dict[str, Any]
    ) -> Any:
        if nome == "resumo_folha":
            competencia = self._competencia(args, ctx)
            return self._analytics.resumo(
                competencia,
                self._conjunto(args, ctx),
                self._area(args),
            ).model_dump(mode="json")
        if nome == "serie_folha":
            de, ate = self._periodo(args)
            dados = self._analytics.serie(
                self._conjunto(args, ctx),
                str(args.get("metrica") or "soma_bruto"),
                de,
                ate,
                self._area(args),
                str(args.get("precos") or "nominal"),
                args.get("referencia"),
            ).model_dump(mode="json")
            pontos = dados.get("pontos") or []
            if len(pontos) > MAX_PONTOS_SERIE:
                dados["pontos"] = pontos[-MAX_PONTOS_SERIE:]
                dados["truncado"] = True
                dados["pontos_omitidos"] = len(pontos) - MAX_PONTOS_SERIE
            return dados
        if nome == "orgaos_resumo":
            competencia = self._competencia(args, ctx)
            dados = self._analytics.orgaos(
                competencia, self._conjunto(args, ctx)
            ).model_dump(mode="json")
            orgaos = dados.get("orgaos") or []
            if len(orgaos) > MAX_ORGAOS:
                dados["orgaos"] = orgaos[:MAX_ORGAOS]
                dados["orgaos_omitidos"] = len(orgaos) - MAX_ORGAOS
            return dados
        if nome == "anomalias_resumo":
            competencia = self._competencia(args, ctx)
            metodo = str(args.get("metodo") or "iqr")
            limiar = args.get("limiar")
            return self._analytics.anomalias(
                competencia,
                self._conjunto(args, ctx),
                metodo,
                float(limiar) if limiar is not None else None,
            ).model_dump(mode="json")
        if nome == "teto_resumo":
            competencia = self._competencia(args, ctx)
            return self._analytics.teto(
                competencia, self._conjunto(args, ctx)
            ).model_dump(mode="json")
        if nome == "concentracao_resumo":
            competencia = self._competencia(args, ctx)
            return self._analytics.concentracao(
                competencia, self._conjunto(args, ctx)
            ).model_dump(mode="json")
        if nome == "composicao_resumo":
            competencia = self._competencia(args, ctx)
            return self._analytics.composicao(competencia).model_dump(mode="json")
        if nome == "qualidade_indicadores":
            return [item.model_dump(mode="json") for item in self._qualidade.indicadores()]
        if nome == "fonte_status":
            return self._monitoramento.fonte().model_dump(mode="json")
        if nome == "listar_indicadores":
            return [
                {
                    "id": spec.id,
                    "versao": spec.versao,
                    "titulo": spec.titulo,
                    "nivel": spec.nivel,
                    "categoria": spec.categoria,
                    "conjunto": spec.conjunto,
                }
                for spec in indicators.listar()[:MAX_INDICADORES]
            ]
        if nome == "obter_indicador":
            spec = indicators.obter(str(args.get("id") or ""))
            if spec is None:
                raise ParametroInvalido("indicador não encontrado.", campo="id")
            return spec.como_dict()
        raise ParametroInvalido(f"ferramenta não permitida: {nome}", campo="ferramenta")

    # -- resolução de contexto -------------------------------------------
    def _competencia(self, args: dict[str, Any], ctx: dict[str, Any]) -> str:
        valor = args.get("competencia") or ctx.get("competencia")
        if valor:
            return str(valor)
        competencias = self._ultimas_competencias()
        if not competencias:
            raise ParametroInvalido(
                "informe a competência (AAAAMM); a base não tem competências publicadas.",
                campo="competencia",
            )
        return competencias[-1]

    def _periodo(self, args: dict[str, Any]) -> tuple[str, str]:
        ate = args.get("ate")
        de = args.get("de")
        competencias = self._ultimas_competencias()
        if ate is None:
            if not competencias:
                raise ParametroInvalido("informe o período; não há competências publicadas.", campo="ate")
            ate = competencias[-1]
        if de is None:
            anteriores = [c for c in competencias if c <= str(ate)]
            de = anteriores[-12] if len(anteriores) >= 12 else (anteriores[0] if anteriores else str(ate))
        return str(de), str(ate)

    def _conjunto(self, args: dict[str, Any], ctx: dict[str, Any]) -> str | None:
        return args.get("conjunto") or ctx.get("conjunto") or None

    @staticmethod
    def _area(args: dict[str, Any]) -> str | None:
        return args.get("area") or None

    def _ultimas_competencias(self) -> list[str]:
        try:
            resposta = self._metadata.listar_competencias()
            return sorted(item.competencia for item in resposta.competencias)
        except Exception:  # noqa: BLE001 — dependência opcional
            return []


__all__ = ["TOOL_SPECS", "ToolExecutor"]
