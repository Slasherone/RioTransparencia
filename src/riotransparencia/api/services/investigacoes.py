"""Serviço de investigações: validação, evidências, impacto e dossiê (Fase 7).

O módulo é local e operacional. Ele organiza trabalho humano e **referências**
para dados oficiais; não copia linhas da folha nem transforma hipótese em
conclusão. A conclusão é texto do operador e o dossiê sempre declara limitações.
"""

from __future__ import annotations

import csv
import html
import importlib.util
import io
import logging
import re
import textwrap
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from riotransparencia.api.errors import (
    ParametroInvalido,
    RecursoNaoEncontrado,
    ServicoIndisponivel,
)
from riotransparencia.api.repositories.investigacoes import InvestigacoesRepository
from riotransparencia.api.schemas_investigacoes import (
    ComentarioCreate,
    ComentarioItem,
    DocumentoCreate,
    DocumentoItem,
    EvidenciaCreate,
    EvidenciaItem,
    HistoricoItem,
    ImpactoEvidencia,
    ImpactoInvestigacao,
    ImpactosResponse,
    InvestigacaoCreate,
    InvestigacaoDetalhe,
    InvestigacaoResumo,
    InvestigacaoUpdate,
    InvestigacoesListaResponse,
    ResumoInvestigacoes,
    ShaCompetenciaResponse,
)
from riotransparencia.core.config import Settings
from riotransparencia.db.investigacoes_schema import (
    PRIORIDADES,
    STATUS_INVESTIGACAO,
)

logger = logging.getLogger(__name__)

_RE_DECIMAL = re.compile(r"^-?\d+(?:\.\d{1,2})?$")
_RE_COMPETENCIA = re.compile(r"^\d{6}$")


def _validar_competencia_texto(competencia: str | None) -> str | None:
    if competencia is None:
        return None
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

ROTULOS_STATUS = {
    "nova": "Nova",
    "em_analise": "Em análise",
    "aguardando_documentacao": "Aguardando documentação",
    "aguardando_validacao": "Aguardando validação",
    "concluida": "Concluída",
    "arquivada": "Arquivada",
}


def _agora() -> str:
    return datetime.now(UTC).isoformat()


def _texto(valor: Any) -> str:
    return html.escape("" if valor is None else str(valor), quote=True)


def _multilinha(valor: Any) -> str:
    return _texto(valor).replace("\n", "<br>")


def _csv_safe(valor: Any) -> str:
    """Evita interpretação de fórmula ao abrir o CSV no Excel/Sheets."""
    texto = "" if valor is None else str(valor)
    if texto.startswith(("=", "+", "-", "@")):
        return "'" + texto
    return texto


class InvestigacoesService:
    """Regras de negócio e geração de dossiê."""

    def __init__(self, settings: Settings) -> None:
        self._repo = InvestigacoesRepository(settings)

    # ------------------------------------------------------------- validação
    def _validar_status(self, status: str | None) -> str | None:
        if status is None:
            return None
        if status not in STATUS_INVESTIGACAO:
            raise ParametroInvalido(
                "status inválido: " + ", ".join(STATUS_INVESTIGACAO), campo="status"
            )
        return status

    def _validar_prioridade(self, prioridade: str | None) -> str | None:
        if prioridade is None:
            return None
        if prioridade not in PRIORIDADES:
            raise ParametroInvalido(
                "prioridade inválida: " + ", ".join(PRIORIDADES), campo="prioridade"
            )
        return prioridade

    @staticmethod
    def _validar_valor_observado(valor: str | None) -> str | None:
        if valor is None or not str(valor).strip():
            return None
        texto = str(valor).strip().replace(",", ".")
        if _RE_DECIMAL.match(texto) is None:
            raise ParametroInvalido(
                "valor_observado deve ser decimal com até 2 casas.", campo="valor_observado"
            )
        try:
            numero = Decimal(texto)
        except InvalidOperation as exc:
            raise ParametroInvalido("valor_observado inválido.", campo="valor_observado") from exc
        if not numero.is_finite():
            raise ParametroInvalido("valor_observado inválido.", campo="valor_observado")
        return format(numero, ".2f")

    @staticmethod
    def _validar_caminho_documento(caminho: str) -> str:
        texto = str(caminho).strip().replace("\\", "/")
        if (
            not texto
            or texto.startswith("/")
            or re.match(r"^[A-Za-z]:", texto)
            or ".." in texto.split("/")
        ):
            raise ParametroInvalido(
                "caminho deve ser relativo ao diretório do projeto, sem '..'.",
                campo="caminho",
            )
        permitidos = ("data/reports/", "data/documents/")
        if not texto.startswith(permitidos):
            raise ParametroInvalido(
                "documentos devem ficar em data/reports/ ou data/documents/.",
                campo="caminho",
            )
        return texto

    # --------------------------------------------------------------- evidências
    def _status_evidencia(
        self, row: Any, sha_cache: dict[str, tuple[str | None, bool]] | None = None
    ) -> tuple[str, str | None]:
        if not row["competencia"] or not row["arquivo_sha256"]:
            return "sem_referencia", None
        competencia = str(row["competencia"])
        if sha_cache is not None and competencia in sha_cache:
            sha_atual, tabela_ok = sha_cache[competencia]
        else:
            sha_atual, _run, tabela_ok = self._repo.sha_atual(competencia)
            if sha_cache is not None:
                sha_cache[competencia] = (sha_atual, tabela_ok)
        if not tabela_ok:
            return "indisponivel", None
        if sha_atual is None:
            return "ausente", None
        registrado = row["revalidado_sha256"] or row["arquivo_sha256"]
        return ("ok" if registrado == sha_atual else "alterado"), sha_atual

    def _evidencia_item(
        self,
        row: Any,
        status: str | None = None,
        sha_atual: str | None = None,
        sha_cache: dict[str, tuple[str | None, bool]] | None = None,
    ):
        if status is None:
            status, sha_atual = self._status_evidencia(row, sha_cache)
        return EvidenciaItem(
            id=int(row["id"]),
            investigacao_id=int(row["investigacao_id"]),
            titulo=str(row["titulo"]),
            competencia=row["competencia"],
            arquivo_sha256=row["arquivo_sha256"],
            source_line=row["source_line"],
            etl_run_id=row["etl_run_id"],
            criterio=row["criterio"],
            resultado=row["resultado"],
            valor_observado=row["valor_observado"],
            coletado_em=row["coletado_em"],
            base_versao=row["base_versao"],
            revalidado_em=row["revalidado_em"],
            revalidado_sha256=row["revalidado_sha256"],
            created_at=str(row["created_at"]),
            status_revalidacao=status,  # type: ignore[arg-type]
            sha_atual=sha_atual,
        )

    def _impacto_pendente(self, evidencias: list[EvidenciaItem]) -> bool:
        return any(
            evidencia.status_revalidacao in ("alterado", "ausente")
            for evidencia in evidencias
        )

    # ------------------------------------------------------------------ CRUD
    def criar(self, dados: InvestigacaoCreate) -> InvestigacaoDetalhe:
        investigacao_id = self._repo.criar(
            dados.model_dump(exclude_none=False)
        )
        return self.obter(investigacao_id)

    def listar(
        self,
        *,
        status: str | None,
        prioridade: str | None,
        categoria: str | None,
        busca: str | None,
        limit: int,
        offset: int,
    ) -> InvestigacoesListaResponse:
        status = self._validar_status(status)
        prioridade = self._validar_prioridade(prioridade)
        if not 1 <= limit <= 200:
            raise ParametroInvalido("limit deve estar entre 1 e 200.", campo="limit")
        if offset < 0:
            raise ParametroInvalido("offset deve ser não negativo.", campo="offset")
        rows, total, por_status = self._repo.listar(
            status=status,
            prioridade=prioridade,
            categoria=categoria,
            busca=busca,
            limit=limit,
            offset=offset,
        )
        ids = [int(row["id"]) for row in rows]
        evidencias_por_id = self._repo.evidencias_para(ids)
        comentarios_por_id = self._repo.contar_comentarios(ids)
        sha_cache: dict[str, tuple[str | None, bool]] = {}
        itens: list[InvestigacaoResumo] = []
        base_indisponivel = False
        for row in rows:
            evidencias = [
                self._evidencia_item(ev, sha_cache=sha_cache)
                for ev in evidencias_por_id.get(int(row["id"]), [])
            ]
            base_indisponivel = base_indisponivel or any(
                ev.status_revalidacao == "indisponivel" for ev in evidencias
            )
            itens.append(
                InvestigacaoResumo(
                    id=int(row["id"]),
                    titulo=str(row["titulo"]),
                    assunto=str(row["assunto"]),
                    categoria=str(row["categoria"]),
                    prioridade=str(row["prioridade"]),  # type: ignore[arg-type]
                    status=str(row["status"]),  # type: ignore[arg-type]
                    responsavel=row["responsavel"],
                    created_at=str(row["created_at"]),
                    updated_at=str(row["updated_at"]),
                    n_evidencias=len(evidencias),
                    n_comentarios=comentarios_por_id.get(int(row["id"]), 0),
                    revalidacao_pendente=self._impacto_pendente(evidencias),
                )
            )
        avisos = [] if rows else ["nenhuma_investigacao"]
        if base_indisponivel:
            avisos.append("base_sem_tabelas")
        return InvestigacoesListaResponse(
            total=total,
            itens=itens,
            resumo=ResumoInvestigacoes(total=total, por_status=por_status),
            limit=limit,
            offset=offset,
            avisos=avisos,
        )

    def obter(self, investigacao_id: int) -> InvestigacaoDetalhe:
        row = self._repo.obter(investigacao_id)
        if row is None:
            raise RecursoNaoEncontrado("investigação não encontrada.", campo="id")
        sha_cache: dict[str, tuple[str | None, bool]] = {}
        evidencias = [
            self._evidencia_item(ev, sha_cache=sha_cache)
            for ev in self._repo.evidencias(investigacao_id)
        ]
        comentarios = [
            ComentarioItem(**dict(item)) for item in self._repo.comentarios(investigacao_id)
        ]
        documentos = [
            DocumentoItem(**dict(item)) for item in self._repo.documentos(investigacao_id)
        ]
        historico = [
            HistoricoItem(**dict(item)) for item in self._repo.historico(investigacao_id)
        ]
        impactadas = sum(
            1
            for ev in evidencias
            if ev.status_revalidacao in ("alterado", "ausente")
        )
        avisos: list[str] = []
        if impactadas:
            avisos.append("revalidacao_pendente")
        if any(ev.status_revalidacao == "indisponivel" for ev in evidencias):
            avisos.append("base_sem_tabelas")
        return InvestigacaoDetalhe(
            id=int(row["id"]),
            titulo=str(row["titulo"]),
            assunto=str(row["assunto"]),
            categoria=str(row["categoria"]),
            prioridade=str(row["prioridade"]),  # type: ignore[arg-type]
            status=str(row["status"]),  # type: ignore[arg-type]
            responsavel=row["responsavel"],
            observacoes=row["observacoes"],
            conclusoes=row["conclusoes"],
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            archived_at=row["archived_at"],
            evidencias=evidencias,
            comentarios=comentarios,
            documentos=documentos,
            historico=historico,
            revalidacao_pendente=impactadas > 0,
            n_evidencias_impactadas=impactadas,
            formatos_dossie=self._formatos_dossie(),
            avisos=avisos,
        )

    def atualizar(
        self, investigacao_id: int, dados: InvestigacaoUpdate, autor: str | None = None
    ) -> InvestigacaoDetalhe:
        campos = dados.model_dump(exclude_unset=True)
        if not campos:
            raise ParametroInvalido("informe ao menos um campo para atualizar.")
        for obrigatorio in ("titulo", "assunto", "categoria", "prioridade", "status"):
            if obrigatorio in campos and campos[obrigatorio] is None:
                raise ParametroInvalido(
                    f"{obrigatorio} não pode ser nulo.", campo=obrigatorio
                )
        if "status" in campos:
            self._validar_status(campos["status"])
        if "prioridade" in campos:
            self._validar_prioridade(campos["prioridade"])
        if not self._repo.atualizar(investigacao_id, campos, autor=autor):
            raise RecursoNaoEncontrado("investigação não encontrada.", campo="id")
        return self.obter(investigacao_id)

    def comentar(
        self, investigacao_id: int, dados: ComentarioCreate
    ) -> ComentarioItem:
        try:
            comentario_id = self._repo.adicionar_comentario(
                investigacao_id, dados.texto, dados.autor
            )
        except LookupError as exc:
            raise RecursoNaoEncontrado("investigação não encontrada.", campo="id") from exc
        row = next(
            item
            for item in self._repo.comentarios(investigacao_id)
            if int(item["id"]) == comentario_id
        )
        return ComentarioItem(**dict(row))

    def adicionar_evidencia(
        self, investigacao_id: int, dados: EvidenciaCreate, autor: str | None = None
    ) -> EvidenciaItem:
        payload = dados.model_dump()
        payload["valor_observado"] = self._validar_valor_observado(
            payload.get("valor_observado")
        )
        if payload.get("arquivo_sha256"):
            payload["arquivo_sha256"] = payload["arquivo_sha256"].lower()
        payload["competencia"] = _validar_competencia_texto(payload.get("competencia"))
        try:
            evidencia_id = self._repo.adicionar_evidencia(
                investigacao_id, payload, autor
            )
        except LookupError as exc:
            raise RecursoNaoEncontrado("investigação não encontrada.", campo="id") from exc
        row = self._repo.obter_evidencia(investigacao_id, evidencia_id)
        assert row is not None
        return self._evidencia_item(row)

    def revalidar_evidencia(
        self, investigacao_id: int, evidencia_id: int, autor: str | None = None
    ) -> EvidenciaItem:
        row = self._repo.obter_evidencia(investigacao_id, evidencia_id)
        if row is None:
            raise RecursoNaoEncontrado("evidência não encontrada.", campo="evidencia_id")
        if not row["competencia"]:
            raise ParametroInvalido(
                "evidência sem competência não pode ser revalidada.",
                campo="competencia",
            )
        _validar_competencia_texto(str(row["competencia"]))
        if not row["arquivo_sha256"]:
            raise ParametroInvalido(
                "evidência sem SHA-256 não pode ser revalidada.",
                campo="arquivo_sha256",
            )
        sha_atual, _run, tabela_ok = self._repo.sha_atual(str(row["competencia"]))
        if not tabela_ok:
            raise ServicoIndisponivel(
                "As tabelas de ingestão/ETL não estão disponíveis; revalidação indisponível.",
                avisos=["base_sem_tabelas", "revalidacao_indisponivel"],
                campo="competencia",
            )
        if sha_atual is None:
            raise RecursoNaoEncontrado(
                "competência sem build publicado para revalidar.",
                campo="competencia",
            )
        self._repo.revalidar_evidencia(
            investigacao_id, evidencia_id, sha_atual=sha_atual, autor=autor
        )
        atualizado = self._repo.obter_evidencia(investigacao_id, evidencia_id)
        assert atualizado is not None
        return self._evidencia_item(atualizado)

    def adicionar_documento(
        self, investigacao_id: int, dados: DocumentoCreate
    ) -> DocumentoItem:
        payload = dados.model_dump()
        payload["caminho"] = self._validar_caminho_documento(payload["caminho"])
        try:
            documento_id = self._repo.adicionar_documento(investigacao_id, payload)
        except LookupError as exc:
            raise RecursoNaoEncontrado("investigação não encontrada.", campo="id") from exc
        row = next(
            item
            for item in self._repo.documentos(investigacao_id)
            if int(item["id"]) == documento_id
        )
        return DocumentoItem(**dict(row))

    # ---------------------------------------------------------------- impacto
    def sha_atual_competencia(self, competencia: str) -> ShaCompetenciaResponse:
        """SHA do build publicado usado pela revalidação (fonte única)."""
        competencia = _validar_competencia_texto(competencia) or ""
        sha, run, tabela_ok = self._repo.sha_atual(competencia)
        if not tabela_ok:
            return ShaCompetenciaResponse(
                competencia=competencia,
                disponivel=False,
                aviso="base_sem_tabelas",
            )
        if sha is None:
            return ShaCompetenciaResponse(
                competencia=competencia,
                disponivel=False,
                aviso="sem_build_publicado",
            )
        return ShaCompetenciaResponse(
            competencia=competencia,
            sha_atual=sha,
            build_run_id=run,
            disponivel=True,
        )

    def impactos(self) -> ImpactosResponse:
        rows: list[Any] = []
        offset = 0
        total = 0
        while True:
            pagina, total, _por_status = self._repo.listar(limit=1000, offset=offset)
            rows.extend(pagina)
            if not pagina or len(rows) >= total:
                break
            offset += len(pagina)
        ids = [int(row["id"]) for row in rows]
        evidencias_por_id = self._repo.evidencias_para(ids)
        sha_cache: dict[str, tuple[str | None, bool]] = {}
        itens: list[ImpactoInvestigacao] = []
        total_evidencias = 0
        base_indisponivel = False
        for row in rows:
            impactadas: list[ImpactoEvidencia] = []
            for ev in evidencias_por_id.get(int(row["id"]), []):
                status, sha_atual = self._status_evidencia(ev, sha_cache)
                if status == "indisponivel":
                    base_indisponivel = True
                if status not in ("alterado", "ausente"):
                    continue
                total_evidencias += 1
                impactadas.append(
                    ImpactoEvidencia(
                        evidencia_id=int(ev["id"]),
                        titulo=str(ev["titulo"]),
                        competencia=ev["competencia"],
                        source_line=ev["source_line"],
                        status_revalidacao=status,  # type: ignore[arg-type]
                        arquivo_sha256=ev["arquivo_sha256"],
                        revalidado_sha256=ev["revalidado_sha256"],
                        sha_atual=sha_atual,
                    )
                )
            if impactadas:
                itens.append(
                    ImpactoInvestigacao(
                        investigacao_id=int(row["id"]),
                        titulo=str(row["titulo"]),
                        status=str(row["status"]),  # type: ignore[arg-type]
                        evidencias=impactadas,
                    )
                )
        avisos: list[str] = [] if total else ["nenhuma_investigacao"]
        if base_indisponivel:
            avisos.append("base_sem_tabelas")
        return ImpactosResponse(
            total_investigacoes=len(itens),
            total_evidencias=total_evidencias,
            itens=itens,
            avisos=avisos,
        )

    # ---------------------------------------------------------------- dossiê
    def _formatos_dossie(self) -> list[str]:
        formatos = ["html", "csv"]
        if importlib.util.find_spec("reportlab") is not None:
            formatos.append("pdf")
        if importlib.util.find_spec("openpyxl") is not None:
            formatos.append("xlsx")
        return formatos

    def dossie(self, investigacao_id: int, formato: str) -> tuple[bytes, str, str]:
        detalhe = self.obter(investigacao_id)
        if formato == "html":
            return (
                self._dossie_html(detalhe).encode("utf-8"),
                "text/html; charset=utf-8",
                f"investigacao-{investigacao_id}.html",
            )
        if formato == "csv":
            return (
                self._dossie_csv(detalhe).encode("utf-8"),
                "text/csv; charset=utf-8",
                f"investigacao-{investigacao_id}.csv",
            )
        if formato == "pdf":
            if "pdf" not in detalhe.formatos_dossie:
                raise ServicoIndisponivel(
                    "Geração de PDF indisponível: a biblioteca reportlab não está instalada.",
                    avisos=["exportacao_pdf_indisponivel", "instalar_dependencia_autorizada"],
                )
            try:
                conteudo_pdf = self._dossie_pdf(detalhe)
            except ImportError as exc:
                raise ServicoIndisponivel(
                    "Geração de PDF indisponível: falha ao importar reportlab.",
                    avisos=["exportacao_pdf_indisponivel", "dependencia_invalida"],
                ) from exc
            return (
                conteudo_pdf,
                "application/pdf",
                f"investigacao-{investigacao_id}.pdf",
            )
        if formato == "xlsx":
            if "xlsx" not in detalhe.formatos_dossie:
                raise ServicoIndisponivel(
                    "Geração de Excel indisponível: a biblioteca openpyxl não está instalada.",
                    avisos=["exportacao_xlsx_indisponivel", "instalar_dependencia_autorizada"],
                )
            try:
                conteudo_xlsx = self._dossie_xlsx(detalhe)
            except ImportError as exc:
                raise ServicoIndisponivel(
                    "Geração de Excel indisponível: falha ao importar openpyxl.",
                    avisos=["exportacao_xlsx_indisponivel", "dependencia_invalida"],
                ) from exc
            return (
                conteudo_xlsx,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                f"investigacao-{investigacao_id}.xlsx",
            )
        raise ParametroInvalido(
            "formato deve ser html, csv, pdf ou xlsx.", campo="formato"
        )

    def _dossie_html(self, detalhe: InvestigacaoDetalhe) -> str:
        evidencias = "".join(
            f"""
            <tr>
              <td>{ev.id}</td>
              <td>{_texto(ev.titulo)}</td>
              <td>{_texto(ev.competencia or '—')}</td>
              <td>{ev.source_line if ev.source_line is not None else '—'}</td>
              <td class="mono">{_texto(ev.arquivo_sha256 or '—')}</td>
              <td>{_texto(ev.base_versao or '—')}<br><span class="mono">{_texto(ev.etl_run_id or '—')}</span></td>
              <td>{_texto(ev.criterio or '—')}<br>{_texto(ev.resultado or '')}</td>
              <td>{_texto(ev.status_revalidacao)}</td>
            </tr>
            """
            for ev in detalhe.evidencias
        ) or '<tr><td colspan="8">Nenhuma evidência registrada.</td></tr>'
        comentarios = "".join(
            f"<li><strong>{_texto(c.autor or 'operador')}</strong> "
            f"<span class='muted'>{_texto(c.created_at)}</span><br>{_multilinha(c.texto)}</li>"
            for c in detalhe.comentarios
        ) or "<li>Nenhum comentário.</li>"
        documentos = "".join(
            f"<li><strong>{_texto(d.titulo)}</strong> — <span class='mono'>{_texto(d.caminho)}</span>"
            f"{(' · ' + _texto(d.descricao)) if d.descricao else ''}</li>"
            for d in detalhe.documentos
        ) or "<li>Nenhum documento registrado.</li>"
        historico = "".join(
            f"<tr><td>{_texto(h.created_at)}</td><td>{_texto(h.campo)}</td>"
            f"<td>{_texto(h.valor_anterior or '—')}</td><td>{_texto(h.valor_novo or '—')}</td>"
            f"<td>{_texto(h.autor or '—')}</td></tr>"
            for h in detalhe.historico
        )
        return f"""<!doctype html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<title>Dossiê da investigação {detalhe.id} — Rio Transparência</title>
<style>
  @page {{ size: A4; margin: 18mm; }}
  body {{ font-family: Georgia, 'Times New Roman', serif; color: #1d2733; line-height: 1.45; }}
  h1, h2 {{ color: #123b5c; }}
  h1 {{ font-size: 20pt; margin: 0 0 4px; }}
  h2 {{ font-size: 13pt; margin-top: 22px; border-bottom: 1px solid #b9c7d6; padding-bottom: 4px; }}
  .meta {{ font-family: Arial, sans-serif; font-size: 9.5pt; color: #445; }}
  table {{ width: 100%; border-collapse: collapse; font-family: Arial, sans-serif; font-size: 9pt; }}
  th, td {{ border: 1px solid #ccd6e0; padding: 5px 6px; vertical-align: top; text-align: left; }}
  th {{ background: #eef4f9; }}
  .mono {{ font-family: Consolas, monospace; font-size: 8.5pt; word-break: break-all; }}
  .muted {{ color: #667; font-size: 8.5pt; }}
  .box {{ background: #f6f8fa; border-left: 4px solid #4b7fa8; padding: 10px 12px; margin: 12px 0; }}
  .warn {{ background: #fff6e5; border-left-color: #b7791f; }}
  ul {{ margin: 6px 0 6px 18px; }}
  .footer {{ margin-top: 26px; font-size: 8.5pt; color: #555; border-top: 1px solid #ccc; padding-top: 8px; }}
</style>
</head>
<body>
<h1>Dossiê de investigação</h1>
<p class="meta">Rio Transparência · documento de trabalho local · gerado em {_texto(_agora())}</p>

<h2>1. Identificação</h2>
<table>
  <tr><th>ID</th><td>{detalhe.id}</td><th>Título</th><td>{_texto(detalhe.titulo)}</td></tr>
  <tr><th>Assunto</th><td>{_texto(detalhe.assunto)}</td><th>Categoria</th><td>{_texto(detalhe.categoria)}</td></tr>
  <tr><th>Prioridade</th><td>{_texto(detalhe.prioridade)}</td><th>Status</th><td>{_texto(ROTULOS_STATUS.get(detalhe.status, detalhe.status))}</td></tr>
  <tr><th>Responsável</th><td>{_texto(detalhe.responsavel or '—')}</td><th>Criada em</th><td>{_texto(detalhe.created_at)}</td></tr>
  <tr><th>Atualizada em</th><td>{_texto(detalhe.updated_at)}</td><th>Arquivada em</th><td>{_texto(detalhe.archived_at or '—')}</td></tr>
</table>

<h2>2. Observações</h2>
<div class="box">{_multilinha(detalhe.observacoes or 'Sem observações registradas.')}</div>

<h2>3. Evidências e referências</h2>
<table>
  <thead><tr><th>ID</th><th>Título</th><th>Competência</th><th>Linha</th><th>SHA-256</th><th>Base/build</th><th>Critério/resultado</th><th>Revalidação</th></tr></thead>
  <tbody>{evidencias}</tbody>
</table>
<p class="muted">A evidência é uma referência ao arquivo/registro oficial, não uma cópia da linha. SHA-256, linha, base e build permitem auditoria local; o hash é exibido completo.</p>

<h2>4. Comentários</h2>
<ul>{comentarios}</ul>

<h2>5. Documentos</h2>
<ul>{documentos}</ul>

<h2>6. Histórico</h2>
<table>
  <thead><tr><th>Data</th><th>Campo</th><th>Anterior</th><th>Novo</th><th>Autor</th></tr></thead>
  <tbody>{historico or '<tr><td colspan="5">Sem histórico.</td></tr>'}</tbody>
</table>

<h2>7. Conclusões do operador</h2>
<div class="box">{_multilinha(detalhe.conclusoes or 'Sem conclusão registrada.')}</div>

<h2>8. Metodologia e limitações</h2>
<ul>
  <li>Os dados de origem são públicos e processados localmente; nenhum dado pessoal foi enviado a serviço externo.</li>
  <li>Evidências apontam para competência, SHA-256, linha e build; a revalidação é necessária quando o arquivo publicado muda.</li>
  <li>Valor elevado, anomalia estatística ou possível extrapolação de teto <strong>não comprovam irregularidade</strong>.</li>
  <li>Ausência de registro não confirma desligamento; a fonte não traz situação funcional, cargo ou admissão.</li>
  <li>Este dossiê organiza hipóteses e referências; não é conclusão jurídica nem acusação.</li>
</ul>

<div class="footer">
  Documento gerado pelo Rio Transparência a partir de dados operacionais locais.
  Investigações e conclusões são trabalho humano e devem ser revisadas antes de qualquer uso externo.
</div>
</body>
</html>"""

    def _dossie_csv(self, detalhe: InvestigacaoDetalhe) -> str:
        buffer = io.StringIO(newline="")
        writer = csv.writer(buffer)
        writer.writerow(
            [
                "secao",
                "id",
                "campo1",
                "campo2",
                "campo3",
                "campo4",
                "campo5",
                "campo6",
                "campo7",
                "campo8",
                "campo9",
                "campo10",
            ]
        )
        writer.writerow(
            [
                "investigacao",
                detalhe.id,
                _csv_safe(detalhe.titulo),
                _csv_safe(detalhe.assunto),
                _csv_safe(detalhe.categoria),
                detalhe.prioridade,
                detalhe.status,
                _csv_safe(detalhe.responsavel or ""),
            ]
        )
        writer.writerow(
            [
                "investigacao_datas",
                detalhe.id,
                detalhe.created_at,
                detalhe.updated_at,
                detalhe.archived_at or "",
                "",
                "",
                "",
            ]
        )
        writer.writerow(
            ["observacoes", detalhe.id, _csv_safe(detalhe.observacoes or ""), "", "", "", "", ""]
        )
        for ev in detalhe.evidencias:
            writer.writerow(
                [
                    "evidencia",
                    ev.id,
                    _csv_safe(ev.titulo),
                    ev.competencia or "",
                    ev.arquivo_sha256 or "",
                    ev.source_line or "",
                    ev.status_revalidacao,
                    _csv_safe(ev.criterio or ""),
                    _csv_safe(ev.resultado or ""),
                    _csv_safe(ev.base_versao or ""),
                    _csv_safe(ev.etl_run_id or ""),
                    ev.revalidado_sha256 or "",
                ]
            )
        for comentario in detalhe.comentarios:
            writer.writerow(
                [
                    "comentario",
                    comentario.id,
                    _csv_safe(comentario.autor or ""),
                    comentario.created_at,
                    _csv_safe(comentario.texto),
                    "",
                    "",
                    "",
                ]
            )
        for documento in detalhe.documentos:
            writer.writerow(
                [
                    "documento",
                    documento.id,
                    _csv_safe(documento.titulo),
                    _csv_safe(documento.caminho),
                    documento.sha256 or "",
                    _csv_safe(documento.descricao or ""),
                    "",
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )
        for historico in detalhe.historico:
            writer.writerow(
                [
                    "historico",
                    historico.id,
                    _csv_safe(historico.campo),
                    _csv_safe(historico.valor_anterior or ""),
                    _csv_safe(historico.valor_novo or ""),
                    _csv_safe(historico.autor or ""),
                    historico.created_at,
                    "",
                    "",
                    "",
                    "",
                    "",
                ]
            )
        writer.writerow(["conclusoes", detalhe.id, _csv_safe(detalhe.conclusoes or ""), "", "", "", "", ""])
        writer.writerow(["limitacoes", detalhe.id, "não é conclusão jurídica; revisar antes de uso externo", "", "", "", "", ""])
        return buffer.getvalue()

    def _dossie_xlsx(self, detalhe: InvestigacaoDetalhe) -> bytes:
        """Excel com abas de identificação, evidências, comentários e histórico."""
        from openpyxl import Workbook  # type: ignore[import-not-found]

        wb = Workbook()
        resumo = wb.active
        resumo.title = "Investigacao"
        resumo.append(["Campo", "Valor"])
        for campo, valor in (
            ("ID", detalhe.id),
            ("Título", _csv_safe(detalhe.titulo)),
            ("Assunto", _csv_safe(detalhe.assunto)),
            ("Categoria", _csv_safe(detalhe.categoria)),
            ("Prioridade", detalhe.prioridade),
            ("Status", detalhe.status),
            ("Responsável", _csv_safe(detalhe.responsavel or "")),
            ("Criada em", detalhe.created_at),
            ("Atualizada em", detalhe.updated_at),
            ("Arquivada em", detalhe.archived_at or ""),
            ("Observações", _csv_safe(detalhe.observacoes or "")),
            ("Conclusões", _csv_safe(detalhe.conclusoes or "")),
            ("Revalidação pendente", "sim" if detalhe.revalidacao_pendente else "não"),
        ):
            resumo.append([campo, valor])

        def aba(nome: str, cabecalho: list[str], linhas: list[list[object]]) -> None:
            ws = wb.create_sheet(nome)
            ws.append(cabecalho)
            for linha in linhas:
                ws.append([_csv_safe(item) if isinstance(item, str) else item for item in linha])

        aba(
            "Evidencias",
            [
                "ID",
                "Título",
                "Competência",
                "Linha",
                "SHA registrado",
                "Revalidado em",
                "Revalidado SHA",
                "SHA atual",
                "Status",
                "Critério",
                "Resultado",
                "Valor",
                "Base",
                "Build",
                "Coletado em",
            ],
            [
                [
                    ev.id,
                    ev.titulo,
                    ev.competencia or "",
                    ev.source_line or "",
                    ev.arquivo_sha256 or "",
                    ev.revalidado_em or "",
                    ev.revalidado_sha256 or "",
                    ev.sha_atual or "",
                    ev.status_revalidacao,
                    ev.criterio or "",
                    ev.resultado or "",
                    ev.valor_observado or "",
                    ev.base_versao or "",
                    ev.etl_run_id or "",
                    ev.coletado_em or "",
                ]
                for ev in detalhe.evidencias
            ],
        )
        aba(
            "Comentarios",
            ["ID", "Autor", "Data", "Texto"],
            [
                [c.id, c.autor or "", c.created_at, c.texto]
                for c in detalhe.comentarios
            ],
        )
        aba(
            "Documentos",
            ["ID", "Título", "Caminho", "SHA", "Descrição", "Data"],
            [
                [
                    d.id,
                    d.titulo,
                    d.caminho,
                    d.sha256 or "",
                    d.descricao or "",
                    d.created_at,
                ]
                for d in detalhe.documentos
            ],
        )
        aba(
            "Historico",
            ["ID", "Campo", "Anterior", "Novo", "Autor", "Detalhe", "Data"],
            [
                [
                    h.id,
                    h.campo,
                    h.valor_anterior or "",
                    h.valor_novo or "",
                    h.autor or "",
                    h.detalhe or "",
                    h.created_at,
                ]
                for h in detalhe.historico
            ],
        )
        aba(
            "Limitacoes",
            ["Item"],
            [
                ["Documento de trabalho local; não é conclusão jurídica."],
                ["Valor elevado ou outlier não comprova irregularidade."],
                ["Ausência de registro não confirma desligamento."],
                ["Revalidação é explícita e não sobrescreve conclusões."],
            ],
        )
        for ws in wb.worksheets:
            for column_cells in ws.columns:
                largura = max(
                    (len(str(cell.value)) if cell.value is not None else 0)
                    for cell in column_cells
                )
                ws.column_dimensions[column_cells[0].column_letter].width = min(
                    max(largura + 2, 12), 60
                )
        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()

    def _dossie_pdf(self, detalhe: InvestigacaoDetalhe) -> bytes:
        """PDF com reportlab (opcional), com conteúdo completo e quebra de linha."""
        from reportlab.lib.pagesizes import A4  # type: ignore[import-not-found]
        from reportlab.pdfgen import canvas  # type: ignore[import-not-found]

        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=A4)
        _largura, altura = A4
        margem = 48
        y = altura - margem

        def escrever(
            texto: str,
            *,
            fonte: str = "Helvetica",
            tamanho: int = 10,
            salto: int = 14,
        ) -> None:
            nonlocal y
            if y < margem + salto:
                pdf.showPage()
                y = altura - margem
            pdf.setFont(fonte, tamanho)
            pdf.drawString(margem, y, texto)
            y -= salto

        def bloco(texto: str, *, fonte: str = "Helvetica", tamanho: int = 10) -> None:
            largura_caracteres = max(40, int((_largura - 2 * margem) / (tamanho * 0.5)))
            for paragrafo in (texto or "").splitlines() or [""]:
                if not paragrafo.strip():
                    escrever("")
                    continue
                for linha in textwrap.wrap(paragrafo, width=largura_caracteres):
                    escrever(linha, fonte=fonte, tamanho=tamanho)

        escrever(
            "Dossiê de investigação — Rio Transparência",
            fonte="Helvetica-Bold",
            tamanho=15,
            salto=22,
        )
        escrever(
            f"ID {detalhe.id} · {detalhe.titulo}",
            fonte="Helvetica-Bold",
            tamanho=11,
            salto=18,
        )
        bloco(
            f"Status: {detalhe.status} · Prioridade: {detalhe.prioridade} · "
            f"Categoria: {detalhe.categoria} · Assunto: {detalhe.assunto}"
        )
        bloco(
            f"Responsável: {detalhe.responsavel or '—'} · Criada em: {detalhe.created_at} · "
            f"Atualizada em: {detalhe.updated_at} · Arquivada em: {detalhe.archived_at or '—'}"
        )
        escrever("")
        escrever("1. Observações", fonte="Helvetica-Bold")
        bloco(detalhe.observacoes or "Sem observações registradas.")
        escrever("")
        escrever("2. Evidências e referências", fonte="Helvetica-Bold")
        if not detalhe.evidencias:
            bloco("Nenhuma evidência registrada.")
        for ev in detalhe.evidencias:
            bloco(
                f"[{ev.id}] {ev.titulo} | competência {ev.competencia or '—'} | "
                f"linha {ev.source_line or '—'} | revalidação {ev.status_revalidacao} | "
                f"base {ev.base_versao or '—'} | build {ev.etl_run_id or '—'}"
            )
            bloco(f"SHA-256 registrado: {ev.arquivo_sha256 or '—'}", tamanho=8)
            bloco(f"SHA-256 atual: {ev.sha_atual or '—'}", tamanho=8)
            bloco(
                f"Critério: {ev.criterio or '—'} | resultado: {ev.resultado or '—'} | "
                f"valor observado: {ev.valor_observado or '—'} | coletado em: {ev.coletado_em or '—'}"
            )
        escrever("")
        escrever("3. Comentários", fonte="Helvetica-Bold")
        if not detalhe.comentarios:
            bloco("Nenhum comentário.")
        for comentario in detalhe.comentarios:
            bloco(
                f"{comentario.autor or 'operador'} · {comentario.created_at}: {comentario.texto}"
            )
        escrever("")
        escrever("4. Documentos", fonte="Helvetica-Bold")
        if not detalhe.documentos:
            bloco("Nenhum documento registrado.")
        for documento in detalhe.documentos:
            bloco(
                f"{documento.titulo} · {documento.caminho} · SHA: {documento.sha256 or '—'} · "
                f"{documento.descricao or ''}"
            )
        escrever("")
        escrever("5. Histórico", fonte="Helvetica-Bold")
        for item in detalhe.historico:
            bloco(
                f"{item.created_at} · {item.campo}: {item.valor_anterior or '—'} -> "
                f"{item.valor_novo or '—'} · {item.autor or '—'}"
            )
        escrever("")
        escrever("6. Conclusões do operador", fonte="Helvetica-Bold")
        bloco(detalhe.conclusoes or "Sem conclusão registrada.")
        escrever("")
        escrever("7. Metodologia e limitações", fonte="Helvetica-Bold")
        bloco(
            "Os dados de origem são públicos e processados localmente; nenhum dado pessoal foi "
            "enviado a serviço externo. Evidências apontam para competência, SHA-256, linha e build; "
            "a revalidação é explícita e não sobrescreve conclusões. Valor elevado, anomalia "
            "estatística ou possível extrapolação de teto não comprovam irregularidade. Ausência de "
            "registro não confirma desligamento. Este documento organiza hipóteses e referências; "
            "não é conclusão jurídica nem acusação.",
            tamanho=9,
        )
        pdf.showPage()
        pdf.save()
        return buffer.getvalue()


__all__ = ["ROTULOS_STATUS", "InvestigacoesService"]
