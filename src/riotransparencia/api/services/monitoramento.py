"""Monitoramento e Central de Inteligência (Fase 7).

O módulo compõe analytics existentes (órgãos, supersalários, anomalias) com o
estado da fonte e alertas operacionais. Nenhum valor individual é copiado para
alertas; favoritos de matrícula são apenas referências locais e o painel
individual reutiliza a porta detalhada existente.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from riotransparencia.api.errors import ParametroInvalido, RecursoNaoEncontrado
from riotransparencia.api.repositories.monitoramento import MonitoramentoRepository
from riotransparencia.api.schemas_monitoramento import (
    AlertaItem,
    AlertasResponse,
    AlertaUpdate,
    AvaliacaoResponse,
    CentralFinding,
    CentralResponse,
    FalhaColetaItem,
    FalhaEtlItem,
    FavoritoCreate,
    FavoritoItem,
    FavoritosResponse,
    FonteResponse,
    IndividualItem,
    IndividualResponse,
    InstitucionalItem,
    InstitucionalResponse,
    QualidadeFonteItem,
    RegraHistoricoItem,
    RegraHistoricoResponse,
    RegraItem,
    RegrasResponse,
    RegraUpdate,
)
from riotransparencia.api.services.analytics import AnalyticsService
from riotransparencia.api.services.metadata import MetadataService
from riotransparencia.core.config import Settings

logger = logging.getLogger(__name__)

_RE_MATRICULA = re.compile(r"^[0-9A-Za-z._-]{1,32}$")
_RE_ORGAO = re.compile(r"^[0-9A-Za-z._-]{1,64}$")
_RE_COMPETENCIA = re.compile(r"^\d{6}$")

STATUS_ALERTA = ("novo", "lido", "arquivado")
SEVERIDADES = ("info", "atencao", "alta")

_PARAMETROS_PERMITIDOS: dict[str, set[str]] = {
    "variacao_orgao": {"limiar_pct", "min_registros"},
    "falha_coleta": {"janela_dias"},
    "falha_etl": {"janela_dias"},
    "qualidade_integridade": set(),
}


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _money(value: Any) -> str:
    if value is None:
        return "0.00"
    if isinstance(value, Decimal):
        return format(value.quantize(Decimal("0.01")), "f")
    return format(Decimal(str(value)).quantize(Decimal("0.01")), "f")


def _pct(atual: Decimal, anterior: Decimal) -> float | None:
    if anterior == 0:
        return None
    return round(float((atual - anterior) / anterior) * 100, 2)


def _competencia_anterior(competencias: list[str], atual: str) -> str | None:
    anteriores = [c for c in competencias if c < atual]
    return anteriores[-1] if anteriores else None


class MonitoramentoService:
    """Serviço de monitoramento operacional e Central."""

    def __init__(
        self,
        settings: Settings,
        analytics: AnalyticsService | None = None,
        metadata: MetadataService | None = None,
    ) -> None:
        self._settings = settings
        self._repo = MonitoramentoRepository(settings)
        self._analytics = analytics or AnalyticsService(settings)
        self._metadata = metadata or MetadataService(settings)

    # ------------------------------------------------------------- validação
    def _validar_competencia(self, competencia: str | None) -> str:
        if competencia is None:
            comps = [item.competencia for item in self._metadata.listar_competencias().competencias]
            if not comps:
                raise RecursoNaoEncontrado("nenhuma competência disponível.", campo="competencia")
            return max(comps)
        texto = str(competencia).strip()
        if _RE_COMPETENCIA.match(texto) is None:
            raise ParametroInvalido("competência deve seguir AAAAMM.", campo="competencia")
        ano, mes = int(texto[:4]), int(texto[4:])
        if not 1990 <= ano <= 2100 or not 1 <= mes <= 12:
            raise ParametroInvalido(
                "competência deve ter ano entre 1990 e 2100 e mês entre 01 e 12.",
                campo="competencia",
            )
        return texto

    def _validar_favorito(self, dados: FavoritoCreate) -> None:
        if dados.tipo == "matricula":
            if _RE_MATRICULA.match(dados.alvo) is None:
                raise ParametroInvalido("matrícula inválida.", campo="alvo")
        elif _RE_ORGAO.match(dados.alvo) is None:
            raise ParametroInvalido("órgão inválido.", campo="alvo")

    # ------------------------------------------------------------- favoritos
    def listar_favoritos(self) -> FavoritosResponse:
        rows = self._repo.listar_favoritos()
        return FavoritosResponse(
            total=len(rows),
            itens=[FavoritoItem(**dict(row)) for row in rows],
            avisos=[] if rows else ["nenhum_favorito"],
        )

    def adicionar_favorito(self, dados: FavoritoCreate) -> FavoritoItem:
        self._validar_favorito(dados)
        row = self._repo.adicionar_favorito(dados.tipo, dados.alvo, dados.rotulo)
        return FavoritoItem(**dict(row))

    def remover_favorito(self, favorito_id: int) -> None:
        if not self._repo.remover_favorito(favorito_id):
            raise RecursoNaoEncontrado("favorito não encontrado.", campo="id")

    def individual(self) -> IndividualResponse:
        favoritos = self._repo.listar_favoritos()
        if not favoritos:
            return IndividualResponse(itens=[], avisos=["nenhum_favorito"])
        institucional: InstitucionalResponse | None = None
        itens: list[IndividualItem] = []
        avisos: list[str] = []
        for row in favoritos:
            tipo = str(row["tipo"])
            alvo = str(row["alvo"])
            if tipo == "orgao":
                if institucional is None:
                    try:
                        institucional = self.institucional(None)
                    except Exception as exc:  # noqa: BLE001
                        avisos.append("institucional_indisponivel")
                        logger.warning("Falha ao carregar institucional: %s", type(exc).__name__)
                        institucional = InstitucionalResponse(
                            competencia="",
                            registros_atual=0,
                            registros_anterior=0,
                            soma_bruta_atual="0",
                            soma_bruta_anterior="0",
                            itens=[],
                        )
                orgao = next((item for item in institucional.itens if item.orgao_id == alvo), None)
                if orgao is None:
                    itens.append(
                        IndividualItem(
                            favorito_id=int(row["id"]),
                            tipo="orgao",
                            alvo=alvo,
                            rotulo=row["rotulo"],
                            disponivel=False,
                            aviso="orgao_sem_dados",
                        )
                    )
                else:
                    itens.append(
                        IndividualItem(
                            favorito_id=int(row["id"]),
                            tipo="orgao",
                            alvo=alvo,
                            rotulo=row["rotulo"],
                            competencia=institucional.competencia,
                            registros=orgao.registros_atual,
                            valor_bruto=orgao.soma_bruta_atual,
                            variacao_pct=orgao.variacao_pct,
                        )
                    )
                continue
            try:
                perfil = self._analytics.perfil(alvo, None, 2)
            except RecursoNaoEncontrado:
                itens.append(
                    IndividualItem(
                        favorito_id=int(row["id"]),
                        tipo="matricula",
                        alvo=alvo,
                        rotulo=row["rotulo"],
                        disponivel=False,
                        aviso="matricula_sem_registro",
                    )
                )
                continue
            por_comp: dict[str, tuple[Decimal, Decimal, int]] = {}
            for registro in perfil.serie:
                bruto, liquido = Decimal(registro.valor_bruto), Decimal(registro.valor_liquido)
                atual = por_comp.get(registro.competencia, (Decimal(0), Decimal(0), 0))
                por_comp[registro.competencia] = (
                    atual[0] + bruto,
                    atual[1] + liquido,
                    atual[2] + 1,
                )
            ordenadas = sorted(por_comp)
            if not ordenadas:
                itens.append(
                    IndividualItem(
                        favorito_id=int(row["id"]),
                        tipo="matricula",
                        alvo=alvo,
                        rotulo=row["rotulo"],
                        disponivel=False,
                        aviso="matricula_sem_registro",
                    )
                )
                continue
            ultima = ordenadas[-1]
            bruto, liquido, registros = por_comp[ultima]
            variacao = (
                _pct(bruto, por_comp[ordenadas[-2]][0]) if len(ordenadas) > 1 else None
            )
            itens.append(
                IndividualItem(
                    favorito_id=int(row["id"]),
                    tipo="matricula",
                    alvo=alvo,
                    rotulo=row["rotulo"],
                    competencia=ultima,
                    registros=registros,
                    valor_bruto=_money(bruto),
                    valor_liquido=_money(liquido),
                    variacao_pct=variacao,
                )
            )
        return IndividualResponse(itens=itens, avisos=avisos)

    # ----------------------------------------------------------- institucional
    def institucional(self, competencia: str | None) -> InstitucionalResponse:
        competencia = self._validar_competencia(competencia)
        comps = sorted(
            item.competencia for item in self._metadata.listar_competencias().competencias
        )
        if competencia not in comps:
            raise RecursoNaoEncontrado(
                "competência não encontrada na base local.", campo="competencia"
            )
        anterior = _competencia_anterior(comps, competencia)
        atual_resp = self._analytics.orgaos(competencia, None)
        anterior_map: dict[str, Any] = {}
        total_anterior = 0
        if anterior is not None:
            anterior_resp = self._analytics.orgaos(anterior, None)
            anterior_map = {item.orgao_id: item for item in anterior_resp.orgaos}
            total_anterior = anterior_resp.cobertura.registros_total
        itens: list[InstitucionalItem] = []
        for item in atual_resp.orgaos:
            antigo = anterior_map.get(item.orgao_id)
            soma_atual = Decimal(item.soma_bruto)
            soma_anterior = Decimal(antigo.soma_bruto) if antigo is not None else Decimal(0)
            itens.append(
                InstitucionalItem(
                    orgao_id=item.orgao_id,
                    orgao=item.orgao,
                    area=item.area,
                    registros_atual=item.registros,
                    soma_bruta_atual=item.soma_bruto,
                    registros_anterior=antigo.registros if antigo is not None else 0,
                    soma_bruta_anterior=antigo.soma_bruto if antigo is not None else "0",
                    variacao_pct=_pct(soma_atual, soma_anterior)
                    if anterior is not None and soma_anterior != 0
                    else None,
                    participacao_atual=item.participacao,
                )
            )
        itens.sort(key=lambda x: abs(x.variacao_pct or 0), reverse=True)
        total_atual = Decimal(atual_resp.cobertura.registros_total)
        soma_atual_total = sum((Decimal(item.soma_bruto) for item in atual_resp.orgaos), Decimal(0))
        soma_anterior_total = sum(
            (Decimal(item.soma_bruto) for item in anterior_map.values()), Decimal(0)
        )
        return InstitucionalResponse(
            competencia=competencia,
            competencia_anterior=anterior,
            registros_atual=int(total_atual),
            registros_anterior=int(total_anterior),
            soma_bruta_atual=_money(soma_atual_total),
            soma_bruta_anterior=_money(soma_anterior_total),
            variacao_pct=_pct(soma_atual_total, soma_anterior_total)
            if anterior is not None and soma_anterior_total != 0
            else None,
            itens=itens,
            avisos=[] if itens else ["sem_orgaos"],
        )

    # ------------------------------------------------------------------ fonte
    def fonte(self) -> FonteResponse:
        competencias = self._metadata.listar_competencias()
        lista = sorted(item.competencia for item in competencias.competencias)
        if not lista:
            return FonteResponse(
                competencias_total=0,
                avisos=["base_sem_competencias"],
            )
        minimo, maximo = lista[0], lista[-1]
        faltantes: list[str] = []
        presentes = set(lista)
        if re.match(r"^\d{6}$", minimo) and re.match(r"^\d{6}$", maximo):
            atual = minimo
            while atual <= maximo:
                if atual not in presentes:
                    faltantes.append(atual)
                ano, mes = int(atual[:4]), int(atual[4:])
                mes += 1
                if mes > 12:
                    ano, mes = ano + 1, 1
                atual = f"{ano:04d}{mes:02d}"
        qualidade = []
        for item in competencias.competencias:
            if item.inspecao is None:
                qualidade.append(
                    QualidadeFonteItem(
                        competencia=item.competencia,
                        integrity_ok=None,
                        aviso="inspecao_ausente",
                    )
                )
            elif item.inspecao.integrity_ok is not True:
                qualidade.append(
                    QualidadeFonteItem(
                        competencia=item.competencia,
                        integrity_ok=item.inspecao.integrity_ok,
                        rows=item.inspecao.rows,
                        aviso="integrity_ok_false",
                    )
                )
        falhas_coleta = [
            FalhaColetaItem(
                id=int(row["id"]),
                started_at=str(row["started_at"]),
                http_status=row["http_status"],
                erro=row["error"],
            )
            for row in self._repo.falhas_coleta(7)
        ]
        falhas_etl = [
            FalhaEtlItem(
                competencia=str(row["competencia"]),
                status=str(row["status"]),
                created_at=str(row["created_at"]),
                motivo=row["motivo_falha"],
            )
            for row in self._repo.falhas_etl(7)
        ]
        avisos = []
        if faltantes:
            avisos.append(f"meses_ausentes:{len(faltantes)}")
        if falhas_coleta:
            avisos.append(f"falhas_coleta:{len(falhas_coleta)}")
        if falhas_etl:
            avisos.append(f"falhas_etl:{len(falhas_etl)}")
        if qualidade:
            avisos.append(f"qualidade:{len(qualidade)}")
        return FonteResponse(
            competencia_minima=minimo,
            competencia_maxima=maximo,
            competencias_total=len(lista),
            meses_ausentes=faltantes,
            falhas_coleta=falhas_coleta[:50],
            falhas_etl=falhas_etl[:50],
            qualidade=qualidade[:50],
            avisos=avisos,
        )

    # ------------------------------------------------------------------ regras
    def _parametros_validos(self, chave: str, parametros: dict[str, Any]) -> dict[str, Any]:
        permitidos = _PARAMETROS_PERMITIDOS.get(chave)
        if permitidos is None:
            raise ParametroInvalido("regra desconhecida.", campo="chave")
        extras = set(parametros) - permitidos
        if extras:
            raise ParametroInvalido(
                f"parâmetros não permitidos: {', '.join(sorted(extras))}.",
                campo="parametros",
            )
        resultado: dict[str, Any] = {}
        if chave == "variacao_orgao":
            if "limiar_pct" in parametros:
                try:
                    limiar = Decimal(str(parametros["limiar_pct"]))
                except InvalidOperation as exc:
                    raise ParametroInvalido("limiar_pct inválido.", campo="limiar_pct") from exc
                if not Decimal(0) <= limiar <= Decimal(1000):
                    raise ParametroInvalido("limiar_pct deve estar entre 0 e 1000.", campo="limiar_pct")
                resultado["limiar_pct"] = str(limiar)
            if "min_registros" in parametros:
                try:
                    minimo = int(parametros["min_registros"])
                except (TypeError, ValueError) as exc:
                    raise ParametroInvalido(
                        "min_registros deve ser inteiro.", campo="min_registros"
                    ) from exc
                if not 1 <= minimo <= 10_000_000:
                    raise ParametroInvalido(
                        "min_registros deve estar entre 1 e 10.000.000.", campo="min_registros"
                    )
                resultado["min_registros"] = minimo
        elif chave in {"falha_coleta", "falha_etl"} and "janela_dias" in parametros:
            try:
                dias = int(parametros["janela_dias"])
            except (TypeError, ValueError) as exc:
                raise ParametroInvalido("janela_dias deve ser inteiro.", campo="janela_dias") from exc
            if not 1 <= dias <= 365:
                raise ParametroInvalido("janela_dias deve estar entre 1 e 365.", campo="janela_dias")
            resultado["janela_dias"] = dias
        return resultado

    def listar_regras(self) -> RegrasResponse:
        rows = self._repo.listar_regras()
        itens = []
        for row in rows:
            try:
                parametros = json.loads(row["parametros"])
            except (TypeError, json.JSONDecodeError):
                parametros = {}
            itens.append(
                RegraItem(
                    chave=str(row["chave"]),
                    nome=str(row["nome"]),
                    descricao=row["descricao"],
                    ativo=bool(row["ativo"]),
                    parametros=parametros,
                    versao=int(row["versao"]),
                    created_at=str(row["created_at"]),
                    updated_at=str(row["updated_at"]),
                )
            )
        return RegrasResponse(itens=itens)

    def atualizar_regra(self, chave: str, dados: RegraUpdate) -> RegraItem:
        atual = self._repo.obter_regra(chave)
        if atual is None:
            raise RecursoNaoEncontrado("regra não encontrada.", campo="chave")
        try:
            atuais = json.loads(atual["parametros"])
        except (TypeError, json.JSONDecodeError):
            atuais = {}
        novos = dict(atuais)
        if dados.parametros is not None:
            validados = self._parametros_validos(chave, dados.parametros)
            novos.update(validados)
        ativo = bool(atual["ativo"]) if dados.ativo is None else dados.ativo
        row = self._repo.atualizar_regra(chave, ativo, novos)
        return RegraItem(
            chave=str(row["chave"]),
            nome=str(row["nome"]),
            descricao=row["descricao"],
            ativo=bool(row["ativo"]),
            parametros=json.loads(row["parametros"]),
            versao=int(row["versao"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    # ---------------------------------------------------------------- alertas
    def historico_regra(self, chave: str) -> RegraHistoricoResponse:
        if self._repo.obter_regra(chave) is None:
            raise RecursoNaoEncontrado("regra não encontrada.", campo="chave")
        itens = []
        for row in self._repo.historico_regra(chave):
            try:
                parametros = json.loads(row["parametros"])
            except (TypeError, json.JSONDecodeError):
                parametros = {}
            itens.append(
                RegraHistoricoItem(
                    id=int(row["id"]),
                    chave=str(row["chave"]),
                    versao=int(row["versao"]),
                    ativo=bool(row["ativo"]),
                    parametros=parametros,
                    created_at=str(row["created_at"]),
                )
            )
        return RegraHistoricoResponse(chave=chave, itens=itens)

    def _regras_ativas(self) -> dict[str, dict[str, Any]]:
        ativas: dict[str, dict[str, Any]] = {}
        for row in self._repo.listar_regras():
            if not bool(row["ativo"]):
                continue
            try:
                ativas[str(row["chave"])] = {
                    "versao": int(row["versao"]),
                    "parametros": json.loads(row["parametros"]),
                }
            except (TypeError, json.JSONDecodeError):
                continue
        return ativas

    def avaliar(self, competencia: str | None) -> AvaliacaoResponse:
        competencia = self._validar_competencia(competencia)
        ativas = self._regras_ativas()
        gerados = 0
        if "variacao_orgao" in ativas:
            parametros = ativas["variacao_orgao"]["parametros"]
            try:
                limiar = Decimal(str(parametros.get("limiar_pct", "10")))
                minimo = int(parametros.get("min_registros", 100))
            except (InvalidOperation, TypeError, ValueError):
                limiar, minimo = Decimal(10), 100
            institucional = self.institucional(competencia)
            for item in institucional.itens:
                if item.variacao_pct is None or item.registros_atual < minimo:
                    continue
                if abs(item.variacao_pct) < float(limiar):
                    continue
                severidade = "alta" if abs(item.variacao_pct) >= float(limiar) * 2 else "atencao"
                self._repo.upsert_alerta(
                    {
                        "regra_chave": "variacao_orgao",
                        "regra_versao": ativas["variacao_orgao"]["versao"],
                        "tipo": "institucional",
                        "competencia": competencia,
                        "alvo": item.orgao_id,
                        "titulo": f"Variação de {item.variacao_pct:.2f}% em {item.orgao}",
                        "detalhe": f"Soma bruta passou de {item.soma_bruta_anterior} para {item.soma_bruta_atual}.",
                        "criterio": f"variação absoluta >= {limiar}% e >= {minimo} registros",
                        "valor_observado": str(item.variacao_pct),
                        "referencia": item.soma_bruta_anterior,
                        "severidade": severidade,
                    }
                )
                gerados += 1
        if "falha_coleta" in ativas:
            dias = int(ativas["falha_coleta"]["parametros"].get("janela_dias", 7))
            falhas = self._repo.falhas_coleta(dias)
            if falhas:
                self._repo.upsert_alerta(
                    {
                        "regra_chave": "falha_coleta",
                        "regra_versao": ativas["falha_coleta"]["versao"],
                        "tipo": "fonte",
                        "competencia": competencia,
                        "alvo": "janela_coleta",
                        "titulo": f"{len(falhas)} falha(s) de coleta nos últimos {dias} dias",
                        "detalhe": "Consulte Monitoramento > Fonte para os detalhes.",
                        "criterio": f"download_history com erro na janela de {dias} dias",
                        "valor_observado": str(len(falhas)),
                        "severidade": "atencao",
                    }
                )
                gerados += 1
        if "falha_etl" in ativas:
            dias = int(ativas["falha_etl"]["parametros"].get("janela_dias", 7))
            for falha in self._repo.falhas_etl(dias):
                self._repo.upsert_alerta(
                    {
                        "regra_chave": "falha_etl",
                        "regra_versao": ativas["falha_etl"]["versao"],
                        "tipo": "fonte",
                        "competencia": falha["competencia"],
                        "alvo": falha["competencia"],
                        "titulo": f"ETL com status {falha['status']} em {falha['competencia']}",
                        "detalhe": falha["motivo_falha"] or "sem motivo registrado",
                        "criterio": f"etl_competencia fora de published/unchanged na janela de {dias} dias",
                        "severidade": "alta",
                    }
                )
                gerados += 1
        if "qualidade_integridade" in ativas:
            for item in self._metadata.listar_competencias().competencias:
                if item.inspecao is not None and item.inspecao.integrity_ok is False:
                    self._repo.upsert_alerta(
                        {
                            "regra_chave": "qualidade_integridade",
                            "regra_versao": ativas["qualidade_integridade"]["versao"],
                            "tipo": "qualidade",
                            "competencia": item.competencia,
                            "alvo": item.competencia,
                            "titulo": f"Integridade reprovada em {item.competencia}",
                            "detalhe": "A inspeção marcou integrity_ok=false.",
                            "criterio": "inspeção estrutural da competência",
                            "severidade": "alta",
                        }
                    )
                    gerados += 1
        return AvaliacaoResponse(
            competencia=competencia,
            gerados=gerados,
            avaliados=len(ativas),
            regras_ativas=sorted(ativas),
            avisos=[] if ativas else ["nenhuma_regra_ativa"],
        )

    def listar_alertas(
        self,
        *,
        status: str | None,
        competencia: str | None,
        limit: int,
        offset: int,
    ) -> AlertasResponse:
        if status is not None and status not in STATUS_ALERTA:
            raise ParametroInvalido(
                "status deve ser novo, lido ou arquivado.", campo="status"
            )
        if competencia is not None:
            competencia = self._validar_competencia(competencia)
        rows, total = self._repo.listar_alertas(
            status=status, competencia=competencia, limit=limit, offset=offset
        )
        itens = [
            AlertaItem(
                id=int(row["id"]),
                regra_chave=str(row["regra_chave"]),
                regra_versao=int(row["regra_versao"]),
                tipo=str(row["tipo"]),
                competencia=row["competencia"],
                alvo=row["alvo"],
                titulo=str(row["titulo"]),
                detalhe=row["detalhe"],
                criterio=row["criterio"],
                valor_observado=row["valor_observado"],
                referencia=row["referencia"],
                severidade=str(row["severidade"]),  # type: ignore[arg-type]
                status=str(row["status"]),  # type: ignore[arg-type]
                created_at=str(row["created_at"]),
                updated_at=str(row["updated_at"]),
            )
            for row in rows
        ]
        return AlertasResponse(
            total=total,
            itens=itens,
            limit=limit,
            offset=offset,
            avisos=[] if total else ["nenhum_alerta"],
        )

    def atualizar_alerta(self, alerta_id: int, dados: AlertaUpdate) -> AlertaItem:
        row = self._repo.atualizar_status_alerta(alerta_id, dados.status)
        if row is None:
            raise RecursoNaoEncontrado("alerta não encontrado.", campo="id")
        return AlertaItem(
            id=int(row["id"]),
            regra_chave=str(row["regra_chave"]),
            regra_versao=int(row["regra_versao"]),
            tipo=str(row["tipo"]),
            competencia=row["competencia"],
            alvo=row["alvo"],
            titulo=str(row["titulo"]),
            detalhe=row["detalhe"],
            criterio=row["criterio"],
            valor_observado=row["valor_observado"],
            referencia=row["referencia"],
            severidade=str(row["severidade"]),  # type: ignore[arg-type]
            status=str(row["status"]),  # type: ignore[arg-type]
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    # ---------------------------------------------------------------- central
    def central(self, competencia: str | None) -> CentralResponse:
        competencia = self._validar_competencia(competencia)
        achados: list[CentralFinding] = []
        avisos: list[str] = []
        try:
            institucional = self.institucional(competencia)
            minimo_central = 100
            for regra in self._repo.listar_regras():
                if str(regra["chave"]) == "variacao_orgao":
                    try:
                        parametros = json.loads(regra["parametros"])
                        minimo_central = int(parametros.get("min_registros", 100))
                    except (TypeError, ValueError, json.JSONDecodeError):
                        pass
                    break
            for item in institucional.itens[:20]:
                if (
                    item.variacao_pct is None
                    or item.registros_atual < minimo_central
                    or item.variacao_pct == 0
                ):
                    continue
                achados.append(
                    CentralFinding(
                        id=f"variacao:{item.orgao_id}",
                        tipo="institucional",
                        titulo=f"Variação de {item.variacao_pct:.2f}% em {item.orgao}",
                        descricao=(
                            f"Soma bruta de {item.soma_bruta_anterior} para {item.soma_bruta_atual} "
                            f"na competência {competencia}."
                        ),
                        competencia=competencia,
                        alvo=item.orgao_id,
                        criterio="variação da soma bruta contra a competência anterior",
                        valor_observado=f"{item.variacao_pct:.2f}%",
                        referencia=item.soma_bruta_anterior,
                        confianca="media",
                        limitacoes=[
                            "variação contábil não é irregularidade",
                            "mapeamento SIGLA_UA é próprio e não oficial",
                        ],
                        hipoteses=["mudança de composição", "evento sazonal", "correção de base"],
                        parametros={
                            "titulo": f"Variação em {item.orgao} ({competencia})",
                            "assunto": item.orgao_id,
                            "categoria": "institucional",
                        },
                    )
                )
        except Exception as exc:  # noqa: BLE001
            avisos.append("institucional_indisponivel")
            logger.warning("Central: institucional falhou (%s).", type(exc).__name__)
        try:
            supersalarios = self._analytics.supersalarios(
                competencia, "folha_mensal", None, None
            )
            faixa = next(
                (
                    f
                    for f in supersalarios.faixas
                    if Decimal(str(f.limite)) == Decimal(50000)
                ),
                None,
            )
            if faixa is not None and faixa.registros:
                achados.append(
                    CentralFinding(
                        id="supersalarios:50000",
                        tipo="remuneracao",
                        titulo=f"{faixa.registros} registros acima de R$ 50 mil",
                        descricao=(
                            f"Soma bruta de {faixa.soma_bruto} em {faixa.matriculas_distintas} "
                            f"matrículas na competência {competencia}."
                        ),
                        competencia=competencia,
                        alvo="faixa:50000",
                        criterio="valor bruto >= R$ 50.000,00 (faixa analítica)",
                        valor_observado=str(faixa.registros),
                        referencia=faixa.soma_bruto,
                        confianca="alta",
                        limitacoes=[
                            "faixa analítica não é limite jurídico",
                            "valor elevado não comprova irregularidade",
                        ],
                        hipoteses=["acúmulo de vínculos", "verbas extraordinárias"],
                        parametros={
                            "titulo": f"Supersalários acima de R$ 50 mil ({competencia})",
                            "assunto": "folha_mensal",
                            "categoria": "remuneracao",
                        },
                    )
                )
        except Exception as exc:  # noqa: BLE001
            avisos.append("supersalarios_indisponivel")
            logger.warning("Central: supersalários falhou (%s).", type(exc).__name__)
        try:
            anomalias = self._analytics.anomalias(competencia, "folha_mensal", "iqr", None)
            if anomalias.outliers:
                achados.append(
                    CentralFinding(
                        id="anomalias:iqr",
                        tipo="estatistica",
                        titulo=f"{anomalias.outliers} outliers por IQR",
                        descricao=(
                            f"Taxa de {anomalias.taxa:.2%} na competência {competencia}; "
                            f"{anomalias.outliers_inferiores} inferiores e "
                            f"{anomalias.outliers_superiores} superiores."
                        ),
                        competencia=competencia,
                        alvo="iqr",
                        criterio=f"IQR limiar {anomalias.limiar}",
                        valor_observado=str(anomalias.outliers),
                        referencia=f"n={anomalias.total_registros}",
                        confianca="media",
                        limitacoes=["outlier não é irregularidade", "duas caudas consideradas"],
                        hipoteses=["evento pontual", "erro de registro", "composição atípica"],
                        parametros={
                            "titulo": f"Outliers IQR ({competencia})",
                            "assunto": "folha_mensal",
                            "categoria": "estatistica",
                        },
                    )
                )
        except Exception as exc:  # noqa: BLE001
            avisos.append("anomalias_indisponivel")
            logger.warning("Central: anomalias falhou (%s).", type(exc).__name__)
        try:
            fonte = self.fonte()
            if fonte.falhas_coleta or fonte.falhas_etl or fonte.qualidade:
                achados.append(
                    CentralFinding(
                        id="fonte:saude",
                        tipo="fonte",
                        titulo=(
                            f"Fonte: {len(fonte.falhas_coleta)} falha(s) de coleta, "
                            f"{len(fonte.falhas_etl)} de ETL e {len(fonte.qualidade)} "
                            "competência(s) com qualidade a revisar"
                        ),
                        descricao=(
                            f"Competências {fonte.competencia_minima}–{fonte.competencia_maxima}; "
                            f"{len(fonte.meses_ausentes)} mês(es) ausente(s) no intervalo."
                        ),
                        competencia=competencia,
                        alvo="fonte",
                        criterio="falhas recentes, lacunas e integrity_ok",
                        valor_observado=str(
                            len(fonte.falhas_coleta)
                            + len(fonte.falhas_etl)
                            + len(fonte.qualidade)
                        ),
                        referencia=f"{fonte.competencias_total} competências",
                        confianca="alta",
                        limitacoes=[
                            "falha/qualidade não altera o dado oficial",
                            "inspeção ausente não é o mesmo que arquivo corrompido",
                        ],
                        hipoteses=["instabilidade da fonte", "coleta incompleta", "mudança de schema"],
                        parametros={
                            "titulo": "Revisar saúde da fonte",
                            "assunto": "fonte",
                            "categoria": "fonte",
                        },
                    )
                )
        except Exception as exc:  # noqa: BLE001
            avisos.append("fonte_indisponivel")
            logger.warning("Central: fonte falhou (%s).", type(exc).__name__)
        try:
            alertas = self.listar_alertas(
                status="novo", competencia=competencia, limit=10, offset=0
            )
            for alerta in alertas.itens[:5]:
                achados.append(
                    CentralFinding(
                        id=f"alerta:{alerta.id}",
                        tipo="alerta",
                        titulo=alerta.titulo,
                        descricao=alerta.detalhe or alerta.criterio or "alerta operacional",
                        competencia=alerta.competencia,
                        alvo=alerta.alvo,
                        criterio=alerta.criterio or "regra de alerta",
                        valor_observado=alerta.valor_observado,
                        referencia=alerta.referencia,
                        confianca="media",
                        limitacoes=["alerta é sinal para revisão humana"],
                        hipoteses=["variação sazonal", "mudança de composição"],
                        parametros={
                            "titulo": alerta.titulo,
                            "assunto": alerta.alvo or "monitoramento",
                            "categoria": "alerta",
                        },
                    )
                )
        except Exception as exc:  # noqa: BLE001
            avisos.append("alertas_indisponiveis")
            logger.warning("Central: alertas falharam (%s).", type(exc).__name__)
        return CentralResponse(
            competencia=competencia,
            gerado_em=_agora(),
            achados=achados,
            avisos=avisos,
        )


__all__ = ["MonitoramentoService"]
