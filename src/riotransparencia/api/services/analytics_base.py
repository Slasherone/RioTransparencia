"""Base: sessão, cache, validações e envelope."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import duckdb

from riotransparencia.analytics import ipca as ipca_mod
from riotransparencia.analytics.mapeamento import (
    AREAS,
)
from riotransparencia.api.errors import (
    ParametroInvalido,
    RecursoNaoEncontrado,
    ServicoIndisponivel,
)
from riotransparencia.api.schemas import (
    CorrecaoInfo,
    Envelope,
    EnvelopeConjunto,
    SeriePonto,
)
from riotransparencia.api.services.analytics_common import (
    _RE_COMPETENCIA,
    _RE_CONJUNTO,
    CACHE_TTL_SECONDS,
    CONJUNTO_PADRAO,
    GRUPOS_COMPARACAO,
    LIMIAR_VARIACAO_MAXIMO,
    LIMIAR_VARIACAO_PADRAO,
    METRICAS_COMPARACAO,
    PRECOS,
    T,
    _agora,
    _areas_com_inferencia,
    _competencia_str,
    _mapeamento_info,
    _money,
    _TTLCache,
    logger,
)
from riotransparencia.core.config import Settings
from riotransparencia.etl.views import AnalyticsSession, open_session, reset_sessions


class AnalyticsBaseMixin:
    """Base: sessão, cache, validações e envelope."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._session: AnalyticsSession | None = None
        self._cache = _TTLCache(CACHE_TTL_SECONDS)
        self._session_lock = threading.Lock()

    # ------------------------------------------------------------- infraestrutura
    @property
    def session(self) -> AnalyticsSession:
        """Sessão DuckDB preguiçosa: criar a app não abre o banco analítico.

        Se a sessão cacheada foi fechada externamente (``reset_sessions``,
        script, falha), devolve/se abre uma nova em vez de reutilizar a morta.
        """
        if self._session is None or self._session.closed:
            with self._session_lock:
                if self._session is None or self._session.closed:
                    self._session = open_session(self._settings)
        return self._session

    def _reabrir_sessao(self) -> None:
        """Fecha a sessão cacheada (se houver) e descarta a referência local."""
        reset_sessions()
        with self._session_lock:
            self._session = None

    def _executar_com_retry(self, operacao: Callable[[], T]) -> T:
        """Executa ``operacao``; em falha do DuckDB, reabre e repete uma vez.

        Depois da segunda falha, converte em ``ServicoIndisponivel`` (503) —
        nunca deixa o stack trace cru chegar à resposta HTTP.
        """
        try:
            return operacao()
        except duckdb.Error as exc:
            logger.warning(
                "Sessão analítica DuckDB falhou (%s); reabrindo e repetindo uma vez.",
                type(exc).__name__,
            )
            try:
                self._reabrir_sessao()
                return operacao()
            except duckdb.Error as exc2:
                logger.error(
                    "Sessão analítica continua indisponível após reabertura (%s).",
                    type(exc2).__name__,
                )
                raise ServicoIndisponivel(
                    "O serviço analítico está temporariamente indisponível; "
                    "a consulta não pôde ser concluída após reabrir a sessão DuckDB.",
                    avisos=[
                        "sessao_analitica_indisponivel",
                        "reabertura_apos_falha_duckdb",
                    ],
                ) from exc2

    def _competencias_existentes(self) -> set[str]:
        def carregar() -> set[str]:
            linhas = self.session.query("SELECT DISTINCT competencia FROM v_pagamento ORDER BY 1")
            return {_competencia_str(linha[0]) for linha in linhas}

        return self._cache.get_or_set(("meta", "competencias"), carregar)

    def _competencias_do_conjunto(self, conjunto_id: str, conjunto_versao: int) -> list[str]:
        def carregar() -> list[str]:
            linhas = self.session.query(
                "SELECT DISTINCT competencia FROM v_folha_conjunto "
                "WHERE conjunto_id = ? AND conjunto_versao = ? ORDER BY competencia",
                [conjunto_id, conjunto_versao],
            )
            return [_competencia_str(linha[0]) for linha in linhas]

        return self._cache.get_or_set(
            ("meta", "competencias-conjunto", conjunto_id, conjunto_versao), carregar
        )

    def _conjuntos(self) -> dict[str, dict[str, Any]]:
        def carregar() -> dict[str, dict[str, Any]]:
            diretorio = self._settings.parquet_meta_dir / "conjuntos"
            conjuntos: dict[str, dict[str, Any]] = {}
            if not diretorio.exists():
                return conjuntos
            for caminho in sorted(diretorio.glob("*.json")):
                try:
                    dados = json.loads(caminho.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                identificador = str(dados.get("id", ""))
                versao = int(dados.get("versao", 0))
                atual = conjuntos.get(identificador)
                if atual is None or versao > int(atual.get("versao", 0)):
                    conjuntos[identificador] = dados
            return conjuntos

        return self._cache.get_or_set(("meta", "conjuntos"), carregar)

    def _resolver_conjunto(self, conjunto: str | None) -> tuple[str, int]:
        bruto = (conjunto or CONJUNTO_PADRAO).strip()
        casamento = _RE_CONJUNTO.match(bruto)
        if casamento is None:
            raise ParametroInvalido(
                "conjunto deve ter o formato 'id' ou 'id@versao'.", campo="conjunto"
            )
        identificador = casamento.group(1)
        versao_texto = casamento.group(2)
        definicao = self._conjuntos().get(identificador)
        if definicao is None:
            raise RecursoNaoEncontrado(
                f"Conjunto de folha {identificador!r} desconhecido.", campo="conjunto"
            )
        versao = int(definicao.get("versao", 0))
        if versao_texto is not None and int(versao_texto) != versao:
            raise RecursoNaoEncontrado(
                f"Conjunto {identificador}@{versao_texto} desconhecido; "
                f"a versão publicada é {identificador}@{versao}.",
                campo="conjunto",
            )
        return identificador, versao

    def _validar_competencia(self, competencia: str) -> str:
        if not _RE_COMPETENCIA.match(competencia):
            raise ParametroInvalido(
                "competência deve seguir o formato AAAAMM.", campo="competencia"
            )
        if competencia not in self._competencias_existentes():
            raise RecursoNaoEncontrado(
                f"Competência {competencia} não encontrada.", campo="competencia"
            )
        return competencia

    def _validar_periodo(self, de: str, ate: str) -> tuple[str, str]:
        for campo, valor in (("de", de), ("ate", ate)):
            if not _RE_COMPETENCIA.match(valor):
                raise ParametroInvalido(f"{campo} deve seguir o formato AAAAMM.", campo=campo)
            if valor not in self._competencias_existentes():
                raise RecursoNaoEncontrado(f"Competência {valor} não encontrada.", campo=campo)
        if int(de) > int(ate):
            raise ParametroInvalido("'de' deve ser menor ou igual a 'ate'.", campo="de")
        return de, ate

    def _validar_area(self, area: str | None) -> str | None:
        """Aceita apenas as cinco áreas do mapeamento; desconhecida é 422."""
        if area is None:
            return None
        texto = area.strip()
        if texto not in AREAS:
            raise ParametroInvalido(
                "area deve ser uma das áreas do mapeamento: " + ", ".join(AREAS) + ".",
                campo="area",
            )
        return texto

    def _avisos_area(self, area: str | None) -> list[str]:
        """Sinaliza quando o recorte inclui classificação inferida (`E`/`S`)."""
        if area is not None and area in _areas_com_inferencia():
            return ["area_inclui_classificacao_inferida"]
        return []

    def _filtros_mapeamento(self, area: str | None) -> dict[str, Any]:
        return {"area": area, "mapeamento": _mapeamento_info()}

    # ------------------------------------------------- correção monetária (IPCA)
    def _validar_precos(self, precos: str | None) -> str:
        valor = (precos or "nominal").strip().lower()
        if valor not in PRECOS:
            raise ParametroInvalido(
                "precos deve ser 'nominal' ou 'real'.", campo="precos"
            )
        return valor

    def _validar_referencia(self, referencia: str | None) -> str | None:
        if referencia is None or not str(referencia).strip():
            return None
        texto = str(referencia).strip()
        if _RE_COMPETENCIA.match(texto) is None or not 1 <= int(texto[4:]) <= 12:
            raise ParametroInvalido(
                "referencia deve seguir o formato AAAAMM.", campo="referencia"
            )
        return texto

    def _ipca_serie(self):
        """Série local do IPCA com cache curto; ``None`` quando ausente."""
        return self._cache.get_or_set(
            ("ipca", "serie"), lambda: ipca_mod.carregar(self._settings)
        )

    def _correcao_info(
        self,
        precos: str,
        referencia: str | None,
        competencias: list[str],
        *,
        monetaria: bool,
        referencia_padrao: str | None = None,
    ) -> tuple[CorrecaoInfo, list[str]]:
        """Monta o bloco ``correcao`` sem nunca falhar a resposta.

        ``tipo="real"`` só é declarado quando todas as competências monetárias
        do recorte existem na série. Qualquer ausência volta nominal com aviso.
        A referência padrão é o fim do intervalo consultado (``referencia_padrao``),
        não a última competência que por acaso tem registro.
        """
        ref_solicitada = referencia or referencia_padrao
        if precos == "nominal":
            return CorrecaoInfo(tipo="nominal", referencia=ref_solicitada), []
        if not monetaria:
            return (
                CorrecaoInfo(
                    tipo="nominal",
                    referencia=ref_solicitada,
                    observacao="correcao_nao_aplicavel_a_contagem",
                ),
                ["correcao_ignorada_para_contagem"],
            )
        if not competencias:
            return CorrecaoInfo(tipo="nominal", referencia=ref_solicitada), []
        serie = self._ipca_serie()
        if serie is None:
            return (
                CorrecaoInfo(
                    tipo="nominal",
                    referencia=ref_solicitada,
                    observacao="serie_ipca_indisponivel",
                ),
                ["ipca_indisponivel"],
            )
        ref = ref_solicitada or serie.ultimo
        if ref not in serie.serie:
            return (
                CorrecaoInfo(
                    tipo="nominal",
                    serie=serie.id,
                    referencia=ref,
                    fonte=serie.fonte,
                    obtido_em=serie.obtido_em,
                    sha256=serie.sha256,
                    observacao="serie_ipca_indisponivel",
                ),
                ["ipca_indisponivel", f"referencia_fora_da_serie:{ref}"],
            )
        faltantes = [competencia for competencia in competencias if competencia not in serie.serie]
        if faltantes:
            return (
                CorrecaoInfo(
                    tipo="nominal",
                    serie=serie.id,
                    referencia=ref,
                    fonte=serie.fonte,
                    obtido_em=serie.obtido_em,
                    sha256=serie.sha256,
                    observacao="serie_ipca_indisponivel",
                ),
                ["ipca_indisponivel", f"ipca_sem_competencia:{faltantes[0]}"],
            )
        return (
            CorrecaoInfo(
                tipo="real",
                serie=serie.id,
                referencia=ref,
                fonte=serie.fonte,
                obtido_em=serie.obtido_em,
                sha256=serie.sha256,
            ),
            [],
        )

    def _corrigir_pontos(
        self, pontos: list[SeriePonto], correcao: CorrecaoInfo
    ) -> list[SeriePonto]:
        """Aplica o fator do IPCA a pontos monetários; mantém tudo em Decimal."""
        if correcao.tipo != "real" or correcao.referencia is None:
            return pontos
        serie = self._ipca_serie()
        if serie is None:
            return pontos
        corrigidos: list[SeriePonto] = []
        for ponto in pontos:
            valor = ponto.valor
            if not isinstance(valor, str):
                corrigidos.append(ponto)
                continue
            try:
                fator = ipca_mod.fator(serie, ponto.competencia, correcao.referencia)
                corrigido = ipca_mod.deflacionar(Decimal(valor), fator)
            except (ipca_mod.IpcaIndisponivel, ValueError):
                corrigidos.append(ponto)
                continue
            corrigidos.append(SeriePonto(competencia=ponto.competencia, valor=_money(corrigido)))
        return corrigidos

    # --------------------------------------------------------- comparação (k)
    def _validar_grupo(self, grupo: str | None) -> str:
        valor = (grupo or "orgao").strip().lower()
        if valor not in GRUPOS_COMPARACAO:
            raise ParametroInvalido(
                "grupo deve ser 'orgao', 'area' ou 'geral'.", campo="grupo"
            )
        return valor

    def _validar_metrica_comparacao(self, metrica: str | None) -> str:
        valor = (metrica or "bruto").strip().lower()
        if valor not in METRICAS_COMPARACAO:
            raise ParametroInvalido(
                "metrica deve ser 'bruto' ou 'liquido'.", campo="metrica"
            )
        return valor

    def _validar_limiar_variacao(self, limiar: Decimal | float | None) -> Decimal:
        valor = LIMIAR_VARIACAO_PADRAO if limiar is None else Decimal(str(limiar))
        if valor < 0 or valor > LIMIAR_VARIACAO_MAXIMO:
            raise ParametroInvalido(
                f"limiar_variacao deve estar entre 0 e {LIMIAR_VARIACAO_MAXIMO}.",
                campo="limiar_variacao",
            )
        return valor

    def _etl_run_ids(self, competencias: list[str]) -> list[str]:
        if not competencias:
            return []

        def carregar() -> list[str]:
            # O ponteiro `_meta/competencia` é a fonte de verdade do build
            # publicado (D014) e é minúsculo: consultá-lo evita varrer o fato
            # inteiro só para montar o envelope.
            ponteiro = self._settings.parquet_meta_dir / "competencia" / "data.parquet"
            if not ponteiro.exists():
                return []
            valores = [int(c) for c in competencias]
            marcadores = ", ".join("?" for _ in valores)
            linhas = self.session.query(
                f"SELECT DISTINCT etl_run_id FROM read_parquet(?) "
                f"WHERE competencia IN ({marcadores}) ORDER BY etl_run_id",
                [ponteiro.as_posix(), *valores],
            )
            return [str(linha[0]) for linha in linhas if linha[0] is not None]

        chave = ("etl_run_ids", tuple(sorted(competencias)))
        return self._cache.get_or_set(chave, carregar)

    def _envelope(
        self,
        competencias: list[str],
        conjunto: tuple[str, int] | None,
        filtros: dict[str, Any],
        limitacoes: list[str],
    ) -> Envelope:
        competencias = sorted(competencias)
        return Envelope(
            fontes=[f"ArquivoTC{c}.csv" for c in competencias],
            competencias=competencias,
            conjunto=(EnvelopeConjunto(id=conjunto[0], versao=conjunto[1]) if conjunto else None),
            etl_run_ids=self._etl_run_ids(competencias),
            gerado_em=_agora(),
            filtros=filtros,
            limitacoes=limitacoes,
        )


__all__ = ["AnalyticsBaseMixin"]
