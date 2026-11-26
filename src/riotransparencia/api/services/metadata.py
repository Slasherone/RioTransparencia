"""Serviços de metadados e agregados da base coletada.

Esta camada concentra a lógica de negócio (junção entre o registro operacional,
as inspeções e os catálogos) e devolve modelos Pydantic. As rotas apenas
validam entrada, chamam o serviço e traduzem "não encontrado" em 404.

Privacidade: nenhuma função aqui lê os CSVs de ``data/raw``. Só são lidos
metadados agregados (JSON de inspeção, catálogos) e contagens do SQLite.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from riotransparencia.api.repositories.catalog import CatalogoSnapshot, CatalogRepository
from riotransparencia.api.repositories.inspections import InspectionRepository
from riotransparencia.api.repositories.sqlite_ro import STATUS_SUCESSO, SqliteOperacional
from riotransparencia.api.schemas import (
    AtualizacaoItem,
    AtualizacoesResponse,
    BaseResumoResponse,
    CompetenciaDetalhe,
    CompetenciaItem,
    CompetenciasResponse,
    Duplicidades,
    EstruturaInspecao,
    HistoricoResumo,
    InspecaoDetalhe,
    InspecaoResumo,
    MissingColuna,
    MissingColunaGlobal,
    Periodo,
    QualidadeCompetencia,
    QualidadeGlobal,
    QualidadeResponse,
    QualidadeResumo,
)
from riotransparencia.core.config import Settings

logger = logging.getLogger(__name__)


def _int_ou_none(valor: Any) -> int | None:
    if valor is None:
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _sha_curto(valor: Any) -> str | None:
    if not isinstance(valor, str) or not valor:
        return None
    return valor[:8]


def _arredondar(valor: float | None, casas: int = 6) -> float | None:
    return None if valor is None else round(valor, casas)


class MetadataService:
    """Junta registro operacional, inspeções e catálogos em respostas da API."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._reader = SqliteOperacional(settings.db_path)
        self._inspections = InspectionRepository(settings.metadata_dir)
        self._catalog = CatalogRepository(settings.metadata_dir)

    # -- /api/status ------------------------------------------------------
    def status_resumo(self) -> dict[str, Any]:
        """Contagens rápidas (somente SQLite) para enriquecer ``/api/status``."""
        estatisticas, _ = self._reader.estatisticas()
        ultima, _ = self._reader.ultima_coleta_historico()
        return {
            "arquivos_registrados": estatisticas["arquivos"],
            "competencias_registradas": estatisticas["competencias"],
            "bytes_registrados": estatisticas["bytes"],
            "ultima_coleta": ultima,
        }

    # -- /api/competencias ------------------------------------------------
    def listar_competencias(self) -> CompetenciasResponse:
        files, aviso = self._reader.listar_files()
        snapshot = self._inspections.snapshot()
        por_competencia = self._files_por_competencia(files)

        avisos: list[str] = []
        if aviso:
            avisos.append(aviso)

        competencias = sorted(set(por_competencia) | set(snapshot.competencias))
        catalogo: CatalogoSnapshot | None = None
        if competencias:
            catalogo = self._catalog.snapshot()
            avisos.extend(catalogo.avisos)

        itens: list[CompetenciaItem] = []
        for competencia in competencias:
            registro = por_competencia.get(competencia)
            inspecao = snapshot.registros.get(competencia)
            if inspecao is None and competencia not in snapshot.falhas:
                avisos.append(f"inspecao_ausente:{competencia}")

            origem = self._origem(competencia, catalogo)
            if origem == "desconhecida":
                avisos.append(f"origem_desconhecida:{competencia}")

            dados_arquivo = self._dados_arquivo(inspecao)
            sha256 = (registro.get("sha256") if registro else None) or dados_arquivo.get("sha256")
            size_bytes = _int_ou_none(registro.get("size_bytes")) if registro else None
            if size_bytes is None:
                size_bytes = _int_ou_none(dados_arquivo.get("size_bytes"))

            itens.append(
                CompetenciaItem(
                    competencia=competencia,
                    status=registro.get("status") if registro else None,
                    size_bytes=size_bytes,
                    sha256=_sha_curto(sha256),
                    collected_at=registro.get("collected_at") if registro else None,
                    origem=origem,
                    inspecao=self._inspecao_resumo(inspecao),
                )
            )

        avisos.extend(snapshot.avisos)
        return CompetenciasResponse(
            total=len(itens), competencias=itens, avisos=sorted(set(avisos))
        )

    # -- /api/competencias/{competencia} ---------------------------------
    def obter_competencia(self, competencia: str) -> CompetenciaDetalhe | None:
        registro, aviso = self._reader.obter_file(competencia)
        snapshot = self._inspections.snapshot()
        inspecao = snapshot.registros.get(competencia)

        if registro is None and competencia not in snapshot.competencias:
            return None

        avisos: list[str] = []
        if aviso:
            avisos.append(aviso)
        catalogo = self._catalog.snapshot()
        avisos.extend(catalogo.avisos)
        avisos.extend(snapshot.avisos_da_competencia(competencia))

        dados_arquivo = self._dados_arquivo(inspecao)
        sha256 = (registro.get("sha256") if registro else None) or dados_arquivo.get("sha256")
        size_bytes = _int_ou_none(registro.get("size_bytes")) if registro else None
        if size_bytes is None:
            size_bytes = _int_ou_none(dados_arquivo.get("size_bytes"))

        url = registro.get("url") if registro else None
        if not url:
            url = catalogo.oficial.get(competencia) or catalogo.extra.get(competencia) or None

        historico = self._historico(registro, avisos)

        return CompetenciaDetalhe(
            competencia=competencia,
            status=registro.get("status") if registro else None,
            size_bytes=size_bytes,
            sha256=sha256 if isinstance(sha256, str) else None,
            sha256_curto=_sha_curto(sha256),
            collected_at=registro.get("collected_at") if registro else None,
            origem=self._origem(competencia, catalogo),
            url=url,
            etag=registro.get("etag") if registro else None,
            last_modified=registro.get("last_modified") if registro else None,
            inspecao=self._inspecao_detalhe(inspecao),
            historico=historico,
            avisos=sorted(set(avisos)),
        )

    # -- /api/atualizacoes ------------------------------------------------
    def listar_atualizacoes(self, *, limit: int, offset: int) -> AtualizacoesResponse:
        total, aviso_total = self._reader.contar_atualizacoes()
        linhas, aviso_linhas = self._reader.listar_atualizacoes(limit=limit, offset=offset)

        avisos = {a for a in (aviso_total, aviso_linhas) if a}
        itens = [
            AtualizacaoItem(
                id=int(linha["id"]),
                competencia=linha.get("competencia"),
                started_at=linha.get("started_at"),
                finished_at=linha.get("finished_at"),
                http_status=_int_ou_none(linha.get("http_status")),
                bytes_downloaded=_int_ou_none(linha.get("bytes_downloaded")),
                attempts=_int_ou_none(linha.get("attempts")),
                bytes_partial=_int_ou_none(linha.get("bytes_partial")),
                error=linha.get("error"),
                status_arquivo=linha.get("status_arquivo"),
            )
            for linha in linhas
        ]
        return AtualizacoesResponse(
            total=total,
            limit=limit,
            offset=offset,
            itens=itens,
            avisos=sorted(avisos),
        )

    # -- /api/base/resumo -------------------------------------------------
    def base_resumo(self) -> BaseResumoResponse:
        files, aviso = self._reader.listar_files()
        snapshot = self._inspections.snapshot()
        por_competencia = self._files_por_competencia(files)
        competencias = sorted(set(por_competencia) | set(snapshot.competencias))

        avisos: list[str] = []
        if aviso:
            avisos.append(aviso)

        bytes_totais = 0
        for competencia in competencias:
            registro = por_competencia.get(competencia)
            inspecao = snapshot.registros.get(competencia)
            bytes_totais += self._tamanho_disco(competencia, registro, inspecao, avisos)

        registros_total = sum(
            _int_ou_none(inspecao.get("rows")) or 0 for inspecao in snapshot.registros.values()
        )
        integras = sum(
            1 for inspecao in snapshot.registros.values() if inspecao.get("integrity_ok") is True
        )
        falhas = sum(
            1 for inspecao in snapshot.registros.values() if inspecao.get("integrity_ok") is False
        )
        com_inspecao = len(snapshot.registros)

        avisos.extend(snapshot.avisos)
        return BaseResumoResponse(
            n_competencias=len(competencias),
            periodo=Periodo(
                minimo=competencias[0] if competencias else None,
                maximo=competencias[-1] if competencias else None,
            ),
            bytes_totais_disco=bytes_totais,
            n_registros=registros_total,
            n_competencias_integridade_falha=falhas,
            ultima_coleta_sucesso=self._ultima_coleta(files),
            qualidade=QualidadeResumo(
                competencias_integras=integras,
                competencias_com_inspecao=com_inspecao,
                competencias_sem_inspecao=max(len(competencias) - com_inspecao, 0),
                taxa_integridade=(_arredondar(integras / com_inspecao) if com_inspecao else None),
            ),
            avisos=sorted(set(avisos)),
        )

    # -- /api/qualidade ---------------------------------------------------
    def qualidade(self) -> QualidadeResponse:
        files, aviso = self._reader.listar_files()
        snapshot = self._inspections.snapshot()
        por_competencia = self._files_por_competencia(files)
        competencias = sorted(set(por_competencia) | set(snapshot.competencias))

        avisos: set[str] = {a for a in (aviso,) if a}
        avisos.update(snapshot.avisos)

        competencias_modelo: list[QualidadeCompetencia] = []
        ordem_colunas: list[str] = []
        agregado: dict[str, dict[str, Any]] = {}
        checks_falhos_total: dict[str, int] = {}

        rows_total = 0
        celulas_total = 0
        integras = 0
        duplicidades_grupos = 0
        duplicidades_redundantes = 0
        duplicidades_envolvidas = 0

        for competencia, inspecao in sorted(snapshot.registros.items()):
            rows = _int_ou_none(inspecao.get("rows"))
            rows_total += rows or 0
            if inspecao.get("integrity_ok") is True:
                integras += 1

            checks = inspecao.get("integrity_checks")
            checks_validos = (
                {str(k): bool(v) for k, v in checks.items()} if isinstance(checks, dict) else {}
            )
            checks_falhos = sorted(k for k, v in checks_validos.items() if not v)
            for check in checks_falhos:
                checks_falhos_total[check] = checks_falhos_total.get(check, 0) + 1

            duplicidades = self._duplicidades(inspecao.get("duplicates"))
            if duplicidades:
                duplicidades_grupos += duplicidades.groups or 0
                duplicidades_redundantes += duplicidades.redundant_rows or 0
                duplicidades_envolvidas += duplicidades.rows_involved or 0

            colunas_com_missing: list[MissingColuna] = []
            missing_total = 0
            colunas = inspecao.get("columns")
            colunas_validas = colunas if isinstance(colunas, list) else []
            for coluna in colunas_validas:
                if not isinstance(coluna, dict):
                    continue
                nome = coluna.get("name")
                if not isinstance(nome, str) or not nome:
                    continue
                ausentes = _int_ou_none(coluna.get("missing_count")) or 0
                taxa = coluna.get("missing_rate")
                taxa_num = float(taxa) if isinstance(taxa, (int, float)) else 0.0

                if nome not in agregado:
                    ordem_colunas.append(nome)
                    agregado[nome] = {
                        "total": 0,
                        "soma_taxa": 0.0,
                        "competencias": 0,
                        "afetadas": 0,
                    }
                alvo = agregado[nome]
                alvo["total"] += ausentes
                alvo["soma_taxa"] += taxa_num
                alvo["competencias"] += 1
                if ausentes > 0:
                    alvo["afetadas"] += 1
                    colunas_com_missing.append(MissingColuna(coluna=nome, missing=ausentes))

                missing_total += ausentes

            celulas_total += (rows or 0) * len(colunas_validas)
            competencias_modelo.append(
                QualidadeCompetencia(
                    competencia=competencia,
                    rows=rows,
                    missing_total=missing_total,
                    colunas_com_missing=colunas_com_missing,
                    duplicidades=duplicidades,
                    integrity_ok=inspecao.get("integrity_ok")
                    if isinstance(inspecao.get("integrity_ok"), bool)
                    else None,
                    integrity_checks=checks_validos,
                    checks_falhos=checks_falhos,
                )
            )

        missing_por_coluna = [
            MissingColunaGlobal(
                coluna=nome,
                missing_total=int(agregado[nome]["total"]),
                missing_rate_media=_arredondar(
                    agregado[nome]["soma_taxa"] / agregado[nome]["competencias"]
                    if agregado[nome]["competencias"]
                    else 0.0
                )
                or 0.0,
                competencias_afetadas=int(agregado[nome]["afetadas"]),
            )
            for nome in ordem_colunas
        ]

        missing_total_global = sum(item.missing_total for item in missing_por_coluna)
        taxa_missing_global = (
            _arredondar(missing_total_global / celulas_total) if celulas_total > 0 else None
        )

        com_inspecao = len(snapshot.registros)
        sem_inspecao = sorted(set(competencias) - set(snapshot.registros))
        for competencia in sem_inspecao:
            avisos.update(snapshot.avisos_da_competencia(competencia))

        return QualidadeResponse(
            resumo_global=QualidadeGlobal(
                competencias_com_inspecao=com_inspecao,
                competencias_integras=integras,
                taxa_integridade=(_arredondar(integras / com_inspecao) if com_inspecao else None),
                rows_total=rows_total,
                rows_media=(_arredondar(rows_total / com_inspecao, 2) if com_inspecao else None),
                duplicidades_grupos_total=duplicidades_grupos,
                duplicidades_linhas_redundantes_total=duplicidades_redundantes,
                duplicidades_rows_involved_total=duplicidades_envolvidas,
                missing_total=missing_total_global,
                taxa_missing_global=taxa_missing_global,
                checks_falhos_total=dict(sorted(checks_falhos_total.items())),
            ),
            missing_por_coluna=missing_por_coluna,
            competencias=competencias_modelo,
            competencias_sem_inspecao=sem_inspecao,
            avisos=sorted(avisos),
        )

    # -- internos ---------------------------------------------------------
    @staticmethod
    def _files_por_competencia(
        files: list[dict[str, Any]],
    ) -> dict[str, dict[str, Any]]:
        """Mantém, por competência, a linha de ``files`` de maior id."""
        por_competencia: dict[str, dict[str, Any]] = {}
        for linha in files:
            competencia = linha.get("competencia")
            if not isinstance(competencia, str) or not competencia:
                continue
            atual = por_competencia.get(competencia)
            if atual is None or int(linha["id"]) > int(atual["id"]):
                por_competencia[competencia] = linha
        return por_competencia

    @staticmethod
    def _origem(competencia: str, catalogo: CatalogoSnapshot | None) -> str:
        if catalogo is None:
            return "desconhecida"
        if competencia in catalogo.oficial:
            return "catalogo"
        if competencia in catalogo.extra:
            return "backfill"
        return "desconhecida"

    @staticmethod
    def _dados_arquivo(inspecao: dict[str, Any] | None) -> dict[str, Any]:
        if not inspecao:
            return {}
        dados = inspecao.get("file")
        return dados if isinstance(dados, dict) else {}

    @staticmethod
    def _estrutura(inspecao: dict[str, Any] | None) -> EstruturaInspecao | None:
        if not inspecao:
            return None
        estrutura = inspecao.get("structure")
        if not isinstance(estrutura, dict):
            return None
        distribuicao = estrutura.get("field_count_distribution")
        return EstruturaInspecao(
            physical_lines=_int_ou_none(estrutura.get("physical_lines")),
            blank_lines=_int_ou_none(estrutura.get("blank_lines")),
            non_empty_lines=_int_ou_none(estrutura.get("non_empty_lines")),
            field_count_distribution=(
                {str(k): int(v) for k, v in distribuicao.items()}
                if isinstance(distribuicao, dict)
                else None
            ),
            distinct_field_counts=_int_ou_none(estrutura.get("distinct_field_counts")),
            ragged=estrutura.get("ragged") if isinstance(estrutura.get("ragged"), bool) else None,
            double_quote_chars=_int_ou_none(estrutura.get("double_quote_chars")),
            double_quote_lines=_int_ou_none(estrutura.get("double_quote_lines")),
        )

    @staticmethod
    def _duplicidades(valor: Any) -> Duplicidades | None:
        if not isinstance(valor, dict):
            return None
        return Duplicidades(
            groups=_int_ou_none(valor.get("groups")),
            rows_involved=_int_ou_none(valor.get("rows_involved")),
            redundant_rows=_int_ou_none(valor.get("redundant_rows")),
        )

    def _inspecao_resumo(self, inspecao: dict[str, Any] | None) -> InspecaoResumo | None:
        if not inspecao:
            return None
        checks = inspecao.get("integrity_checks")
        checks_validos = (
            {str(k): bool(v) for k, v in checks.items()} if isinstance(checks, dict) else {}
        )
        return InspecaoResumo(
            rows=_int_ou_none(inspecao.get("rows")),
            integrity_ok=(
                inspecao.get("integrity_ok")
                if isinstance(inspecao.get("integrity_ok"), bool)
                else None
            ),
            checks_falhos=sorted(k for k, v in checks_validos.items() if not v),
        )

    def _inspecao_detalhe(self, inspecao: dict[str, Any] | None) -> InspecaoDetalhe | None:
        if not inspecao:
            return None
        checks = inspecao.get("integrity_checks")
        checks_validos = (
            {str(k): bool(v) for k, v in checks.items()} if isinstance(checks, dict) else {}
        )
        notas = inspecao.get("notes")
        return InspecaoDetalhe(
            gerado_em=inspecao.get("generated_at")
            if isinstance(inspecao.get("generated_at"), str)
            else None,
            versao=inspecao.get("inspection_version")
            if isinstance(inspecao.get("inspection_version"), str)
            else None,
            rows=_int_ou_none(inspecao.get("rows")),
            rows_expected=_int_ou_none(inspecao.get("rows_expected")),
            integrity_ok=(
                inspecao.get("integrity_ok")
                if isinstance(inspecao.get("integrity_ok"), bool)
                else None
            ),
            integrity_checks=checks_validos,
            checks_falhos=sorted(k for k, v in checks_validos.items() if not v),
            notes=[str(nota) for nota in notas] if isinstance(notas, list) else [],
            structure=self._estrutura(inspecao),
            duplicidades=self._duplicidades(inspecao.get("duplicates")),
        )

    def _historico(self, registro: dict[str, Any] | None, avisos: list[str]) -> HistoricoResumo:
        if registro is None:
            return HistoricoResumo()

        resumo, aviso = self._reader.resumo_historico(int(registro["id"]))
        if aviso:
            avisos.append(aviso)
        por_status, aviso_status = self._reader.historico_por_status(int(registro["id"]))
        if aviso_status:
            avisos.append(aviso_status)

        return HistoricoResumo(
            tentativas=_int_ou_none(resumo.get("tentativas")) or 0,
            por_status_http=por_status,
            sucessos=_int_ou_none(resumo.get("sucessos")) or 0,
            falhas=_int_ou_none(resumo.get("falhas")) or 0,
            bytes_baixados=_int_ou_none(resumo.get("bytes_baixados")) or 0,
            primeira_tentativa_em=resumo.get("primeira"),
            ultima_tentativa_em=resumo.get("ultima"),
            ultima_falha_em=resumo.get("ultima_falha"),
        )

    def _tamanho_disco(
        self,
        competencia: str,
        registro: dict[str, Any] | None,
        inspecao: dict[str, Any] | None,
        avisos: list[str],
    ) -> int:
        dados_arquivo = self._dados_arquivo(inspecao)
        candidatos: list[str] = []
        if registro and registro.get("path"):
            candidatos.append(str(registro["path"]))
        caminho_inspecao = dados_arquivo.get("path")
        if isinstance(caminho_inspecao, str) and caminho_inspecao:
            candidatos.append(caminho_inspecao)

        for relativo in candidatos:
            caminho = Path(relativo)
            if not caminho.is_absolute():
                caminho = self._settings.data_dir / caminho
            try:
                if caminho.is_file():
                    return caminho.stat().st_size
            except OSError:
                continue

        if candidatos:
            avisos.append(f"arquivo_ausente:{competencia}")
        if registro and registro.get("size_bytes") is not None:
            return int(registro["size_bytes"])
        if dados_arquivo.get("size_bytes") is not None:
            return int(dados_arquivo["size_bytes"])
        return 0

    def _ultima_coleta(self, files: list[dict[str, Any]]) -> str | None:
        candidatos = [
            str(linha["collected_at"])
            for linha in files
            if linha.get("status") in STATUS_SUCESSO and linha.get("collected_at")
        ]
        historico, _ = self._reader.ultima_coleta_historico()
        if historico:
            candidatos.append(str(historico))
        return max(candidatos) if candidatos else None
