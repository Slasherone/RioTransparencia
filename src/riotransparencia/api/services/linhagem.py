"""Linhagem navegável de uma competência (Fase 8).

Monta a cadeia física e operacional:

``URL/fonte → arquivo bruto + SHA → inspeção → staging → build/manifest →
ponteiro publicado → registro SQLite``

Cada etapa informa apenas caminho relativo a ``data/``, tamanho, hash e um
detalhe. Nenhum conteúdo de linha é lido. A rota é tolerante a bases
incompletas: etapa ausente vira ``ausente``, nunca erro 500.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import duckdb

from riotransparencia.analytics import indicators
from riotransparencia.api.schemas_qualidade import EtapaLinhagem, LinhagemResponse
from riotransparencia.core.config import Settings

logger = logging.getLogger(__name__)


def _int(valor: Any) -> int | None:
    if valor is None or isinstance(valor, bool):
        return None
    try:
        return int(valor)
    except (TypeError, ValueError):
        return None


def _relativo(settings: Settings, caminho: Path) -> str:
    try:
        return caminho.relative_to(settings.data_dir).as_posix()
    except ValueError:
        return caminho.as_posix()


def _etapa(
    ordem: int,
    nome: str,
    status: str,
    *,
    caminho: str | None = None,
    sha256: str | None = None,
    tamanho: int | None = None,
    detalhe: str | None = None,
) -> EtapaLinhagem:
    return EtapaLinhagem(
        ordem=ordem,
        etapa=nome,
        status=status,  # type: ignore[arg-type]
        caminho=caminho,
        sha256=sha256,
        tamanho_bytes=tamanho,
        detalhe=detalhe,
    )


class LinhagemService:
    """Resolve a cadeia de artefatos de uma competência."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def obter(self, competencia: str) -> LinhagemResponse:
        avisos: list[str] = []
        etapas: list[EtapaLinhagem] = []

        registro = self._registro(competencia, avisos)
        raw_path, raw_sha, raw_size = self._raw(competencia, registro, avisos)
        inspecao_path, inspecao_sha = self._inspecao(competencia, avisos)
        staging_path, staging_sha, staging_size = self._staging(
            competencia, raw_sha, avisos
        )
        manifest_path, manifest_sha, manifest_size, manifest_run = self._manifest(
            competencia, avisos
        )
        publicado = self._publicado(competencia, avisos)
        sqlite_row = self._sqlite(competencia, avisos)

        etapas.append(
            _etapa(
                1,
                "fonte",
                "presente" if registro else "nao_aplicavel",
                detalhe=(
                    f"URL oficial registrada: {registro.get('url')}"
                    if registro and registro.get("url")
                    else "Sem registro de URL para a competência."
                ),
            )
        )
        etapas.append(
            _etapa(
                2,
                "arquivo_bruto",
                "presente" if raw_path else "ausente",
                caminho=_relativo(self._settings, raw_path) if raw_path else None,
                sha256=raw_sha,
                tamanho=raw_size,
                detalhe="CSV oficial preservado; nunca modificado.",
            )
        )
        etapas.append(
            _etapa(
                3,
                "inspecao",
                "presente" if inspecao_path else "ausente",
                caminho=_relativo(self._settings, inspecao_path) if inspecao_path else None,
                sha256=inspecao_sha,
                detalhe="Relatório de schema/qualidade (metadados agregados).",
            )
        )
        etapas.append(
            _etapa(
                4,
                "staging",
                "presente" if staging_path else "ausente",
                caminho=_relativo(self._settings, staging_path) if staging_path else None,
                sha256=staging_sha,
                tamanho=staging_size,
                detalhe="Parquet tipado, 1 linha de origem = 1 linha.",
            )
        )
        etapas.append(
            _etapa(
                5,
                "build",
                "presente" if manifest_path else "ausente",
                caminho=_relativo(self._settings, manifest_path) if manifest_path else None,
                sha256=manifest_sha,
                tamanho=manifest_size,
                detalhe=(
                    f"Build imutável {manifest_run}." if manifest_run else "Manifest não localizado."
                ),
            )
        )
        etapas.append(
            _etapa(
                6,
                "publicacao",
                "presente" if publicado else "ausente",
                caminho="parquet/_meta/competencia/data.parquet",
                sha256=publicado.get("arquivo_sha256") if publicado else None,
                detalhe=(
                    f"Ponteiro publicado aponta para o run {publicado.get('etl_run_id')}."
                    if publicado
                    else "Ponteiro publicado não contém esta competência."
                ),
            )
        )
        etapas.append(
            _etapa(
                7,
                "registro_operacional",
                "presente" if sqlite_row else "ausente",
                detalhe=(
                    f"etl_competencia: status={sqlite_row.get('status')}, "
                    f"run={sqlite_row.get('build_run_id') or sqlite_row.get('run_id')}."
                    if sqlite_row
                    else "Sem linha em etl_competencia."
                ),
            )
        )

        # Divergência explícita entre ponteiro e SQLite.
        if publicado and sqlite_row:
            run_publicado = publicado.get("etl_run_id")
            run_sqlite = sqlite_row.get("build_run_id") or sqlite_row.get("run_id")
            sha_publicado = publicado.get("arquivo_sha256")
            sha_sqlite = sqlite_row.get("arquivo_sha256")
            if run_publicado and run_sqlite and run_publicado != run_sqlite:
                etapas[5] = _etapa(
                    6,
                    "publicacao",
                    "divergente",
                    caminho="parquet/_meta/competencia/data.parquet",
                    sha256=sha_publicado,
                    detalhe=(
                        f"Ponteiro aponta para {run_publicado}, mas o SQLite registra "
                        f"{run_sqlite}."
                    ),
                )
                avisos.append("publicacao_divergente_do_sqlite")
            elif sha_publicado and sha_sqlite and sha_publicado != sha_sqlite:
                avisos.append("sha_publicado_divergente_do_sqlite")

        aplicaveis = [
            spec.chave
            for spec in indicators.listar()
            if spec.categoria in {"analitico", "qualidade"}
        ]
        return LinhagemResponse(
            competencia=competencia,
            etapas=etapas,
            indicadores=aplicaveis,
            avisos=sorted(set(avisos)),
        )

    # -- etapas -----------------------------------------------------------
    def _registro(self, competencia: str, avisos: list[str]) -> dict[str, Any] | None:
        conn, aviso = self._conectar()
        if conn is None:
            if aviso:
                avisos.append(aviso)
            return None
        try:
            linha = conn.execute(
                """
                SELECT id, url, path, sha256, size_bytes, collected_at, status
                  FROM files
                 WHERE competencia = ?
                 ORDER BY id DESC
                 LIMIT 1
                """,
                (competencia,),
            ).fetchone()
        except sqlite3.Error:
            avisos.append("sqlite_sem_tabela_files")
            return None
        finally:
            conn.close()
        return dict(linha) if linha else None

    def _raw(
        self,
        competencia: str,
        registro: dict[str, Any] | None,
        avisos: list[str],
    ) -> tuple[Path | None, str | None, int | None]:
        candidatos: list[Path] = []
        if registro and registro.get("path"):
            candidatos.append(self._settings.data_dir / str(registro["path"]))
        candidatos.append(
            self._settings.raw_dir
            / competencia[:4]
            / competencia[4:]
            / f"ArquivoTC{competencia}.csv"
        )
        for caminho in candidatos:
            try:
                if caminho.is_file():
                    stat = caminho.stat()
                    return caminho, (registro or {}).get("sha256"), stat.st_size
            except OSError:
                continue
        avisos.append("arquivo_bruto_ausente")
        return None, (registro or {}).get("sha256"), None

    def _inspecao(
        self, competencia: str, avisos: list[str]
    ) -> tuple[Path | None, str | None]:
        caminho = self._settings.metadata_dir / f"inspection_{competencia}.json"
        if not caminho.is_file():
            avisos.append("inspecao_ausente")
            return None, None
        sha = None
        try:
            dados = json.loads(caminho.read_text(encoding="utf-8"))
            arquivo = dados.get("file") if isinstance(dados, dict) else None
            if isinstance(arquivo, dict):
                sha = arquivo.get("sha256")
        except (OSError, json.JSONDecodeError):
            avisos.append("inspecao_ilegivel")
        return caminho, sha

    def _staging(
        self, competencia: str, raw_sha: str | None, avisos: list[str]
    ) -> tuple[Path | None, str | None, int | None]:
        base = self._settings.staging_dir / f"competencia={competencia}"
        if not base.is_dir():
            avisos.append("staging_ausente")
            return None, None, None
        candidatos = sorted(base.glob("sha=*/registros.parquet"))
        if not candidatos:
            avisos.append("staging_ausente")
            return None, None, None
        if raw_sha:
            esperado = base / f"sha={raw_sha[:8]}" / "registros.parquet"
            if esperado.is_file():
                caminho = esperado
            else:
                caminho = max(candidatos, key=lambda p: p.stat().st_mtime)
                avisos.append("staging_de_sha_anterior")
        else:
            caminho = max(candidatos, key=lambda p: p.stat().st_mtime)
        try:
            stat = caminho.stat()
            return caminho, raw_sha[:8] if raw_sha else None, stat.st_size
        except OSError:
            avisos.append("staging_ilegivel")
            return None, None, None

    def _manifest(
        self, competencia: str, avisos: list[str]
    ) -> tuple[Path | None, str | None, int | None, str | None]:
        base = self._settings.fact_dir / f"competencia={competencia}"
        candidatos = sorted(base.glob("run=*/manifest.json"))
        if not candidatos:
            avisos.append("manifest_ausente")
            return None, None, None, None
        caminho = max(candidatos, key=lambda p: p.stat().st_mtime)
        run_id = caminho.parent.name.split("=", 1)[-1]
        try:
            stat = caminho.stat()
            return caminho, None, stat.st_size, run_id
        except OSError:
            return None, None, None, run_id

    def _publicado(
        self, competencia: str, avisos: list[str]
    ) -> dict[str, Any] | None:
        ponteiro = self._settings.parquet_meta_dir / "competencia" / "data.parquet"
        if not ponteiro.exists():
            avisos.append("ponteiro_publicado_ausente")
            return None
        try:
            conexao = duckdb.connect(database=":memory:")
            try:
                linha = conexao.execute(
                    f"SELECT competencia, etl_run_id, arquivo_sha256, rows "
                    f"FROM read_parquet('{ponteiro.as_posix()}') "
                    f"WHERE competencia = ?",
                    [int(competencia)],
                ).fetchone()
            finally:
                conexao.close()
        except Exception as exc:  # noqa: BLE001
            logger.info("Ponteiro publicado ilegível: %s", type(exc).__name__)
            avisos.append("ponteiro_publicado_ilegivel")
            return None
        if linha is None:
            return None
        return {
            "competencia": str(int(linha[0])),
            "etl_run_id": linha[1],
            "arquivo_sha256": linha[2],
            "rows": _int(linha[3]),
        }

    def _sqlite(self, competencia: str, avisos: list[str]) -> dict[str, Any] | None:
        conn, aviso = self._conectar()
        if conn is None:
            if aviso:
                avisos.append(aviso)
            return None
        try:
            linha = conn.execute(
                """
                SELECT competencia, status, build_run_id, arquivo_sha256, rows,
                       parquet_path, manifest_path, updated_at
                  FROM etl_competencia
                 WHERE competencia = ?
                 ORDER BY updated_at DESC, id DESC
                 LIMIT 1
                """,
                (competencia,),
            ).fetchone()
        except sqlite3.Error:
            avisos.append("sqlite_sem_tabela_etl_competencia")
            return None
        finally:
            conn.close()
        return dict(linha) if linha else None

    def _conectar(self) -> tuple[sqlite3.Connection | None, str | None]:
        db_path: Path = self._settings.db_path
        if not db_path.exists():
            return None, "banco_ausente"
        try:
            conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True, timeout=5)
        except sqlite3.Error:
            return None, "banco_ilegivel"
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA query_only=ON")
        except sqlite3.Error:  # pragma: no cover
            pass
        return conn, None


__all__ = ["LinhagemService"]
