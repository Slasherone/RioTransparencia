"""Modelos Pydantic v2 das respostas de metadados/agregados da API.

A maioria dos modelos aqui expõe apenas contagens, somas, hashes, tamanhos,
tempos e metadados estruturais. As **portas detalhadas** (D023) —
``RankingItem``, ``AnomaliaRegistroItem`` e ``PerfilResponse`` — são as únicas
que carregam nome, matrícula ou valores individuais, e isso está documentado em
cada modelo. Nomes de colunas aparecem como rótulos de schema (por exemplo,
"MATRICULA" em ``MissingColuna``), nunca como valores.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from riotransparencia.api.schemas_qualidade import ColunaQualidade, IndicadorAvaliado

Origem = Literal["catalogo", "backfill", "desconhecida"]


class _Modelo(BaseModel):
    """Base com ``extra='forbid'``: contrato fechado e explícito."""

    model_config = ConfigDict(extra="forbid")


class InspecaoResumo(_Modelo):
    """Resumo da inspeção usado na listagem de competências."""

    rows: int | None = None
    integrity_ok: bool | None = None
    checks_falhos: list[str] = Field(default_factory=list)


class CompetenciaItem(_Modelo):
    """Uma linha da listagem ``GET /api/competencias``."""

    competencia: str
    status: str | None = None
    size_bytes: int | None = None
    sha256: str | None = Field(default=None, description="8 primeiros caracteres do SHA-256")
    collected_at: str | None = None
    origem: Origem = "desconhecida"
    inspecao: InspecaoResumo | None = None


class CompetenciasResponse(_Modelo):
    """Envelope da listagem de competências."""

    total: int
    competencias: list[CompetenciaItem]
    avisos: list[str] = Field(default_factory=list)


class EstruturaInspecao(_Modelo):
    """``structure`` da inspeção (contagens físicas, sem conteúdo de linha)."""

    physical_lines: int | None = None
    blank_lines: int | None = None
    non_empty_lines: int | None = None
    field_count_distribution: dict[str, int] | None = None
    distinct_field_counts: int | None = None
    ragged: bool | None = None
    double_quote_chars: int | None = None
    double_quote_lines: int | None = None


class Duplicidades(_Modelo):
    """Duplicidades exatas detectadas na inspeção (contagens agregadas)."""

    groups: int | None = None
    rows_involved: int | None = None
    redundant_rows: int | None = None


class InspecaoDetalhe(_Modelo):
    """Detalhe da inspeção de uma competência."""

    gerado_em: str | None = None
    versao: str | None = None
    rows: int | None = None
    rows_expected: int | None = None
    integrity_ok: bool | None = None
    integrity_checks: dict[str, bool] = Field(default_factory=dict)
    checks_falhos: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    structure: EstruturaInspecao | None = None
    duplicidades: Duplicidades | None = None


class HistoricoResumo(_Modelo):
    """Resumo das tentativas de coleta de um arquivo (sem dados pessoais)."""

    tentativas: int = 0
    por_status_http: dict[str, int] = Field(default_factory=dict)
    sucessos: int = 0
    falhas: int = 0
    bytes_baixados: int = 0
    primeira_tentativa_em: str | None = None
    ultima_tentativa_em: str | None = None
    ultima_falha_em: str | None = None


class CompetenciaDetalhe(_Modelo):
    """Resposta de ``GET /api/competencias/{competencia}``."""

    competencia: str
    status: str | None = None
    size_bytes: int | None = None
    sha256: str | None = Field(default=None, description="SHA-256 completo")
    sha256_curto: str | None = Field(default=None, description="8 primeiros caracteres")
    collected_at: str | None = None
    origem: Origem = "desconhecida"
    url: str | None = None
    etag: str | None = None
    last_modified: str | None = None
    inspecao: InspecaoDetalhe | None = None
    historico: HistoricoResumo = Field(default_factory=HistoricoResumo)
    avisos: list[str] = Field(default_factory=list)


class AtualizacaoItem(_Modelo):
    """Uma tentativa de coleta em ``GET /api/atualizacoes``."""

    id: int
    competencia: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    http_status: int | None = None
    bytes_downloaded: int | None = None
    attempts: int | None = None
    bytes_partial: int | None = None
    error: str | None = None
    status_arquivo: str | None = None


class AtualizacoesResponse(_Modelo):
    """Envelope paginado do histórico de coletas."""

    total: int
    limit: int
    offset: int
    itens: list[AtualizacaoItem]
    avisos: list[str] = Field(default_factory=list)


class Periodo(_Modelo):
    """Competência mínima e máxima conhecidas."""

    minimo: str | None = None
    maximo: str | None = None


class QualidadeResumo(_Modelo):
    """Taxa de competências íntegras segundo as inspeções."""

    competencias_integras: int = 0
    competencias_com_inspecao: int = 0
    competencias_sem_inspecao: int = 0
    taxa_integridade: float | None = None


class BaseResumoResponse(_Modelo):
    """Agregados da base em ``GET /api/base/resumo``."""

    n_competencias: int
    periodo: Periodo
    bytes_totais_disco: int
    n_registros: int
    n_competencias_integridade_falha: int
    ultima_coleta_sucesso: str | None = None
    qualidade: QualidadeResumo
    avisos: list[str] = Field(default_factory=list)


class MissingColuna(_Modelo):
    """Coluna com valores ausentes em uma competência."""

    coluna: str
    missing: int


class MissingColunaGlobal(_Modelo):
    """Agregação de valores ausentes de uma coluna em todas as competências."""

    coluna: str
    missing_total: int
    missing_rate_media: float
    competencias_afetadas: int


class QualidadeCompetencia(_Modelo):
    """Qualidade agregada de uma competência."""

    competencia: str
    rows: int | None = None
    missing_total: int = 0
    colunas_com_missing: list[MissingColuna] = Field(default_factory=list)
    duplicidades: Duplicidades | None = None
    integrity_ok: bool | None = None
    integrity_checks: dict[str, bool] = Field(default_factory=dict)
    checks_falhos: list[str] = Field(default_factory=list)


class QualidadeGlobal(_Modelo):
    """Resumo global de qualidade (médias e percentuais)."""

    competencias_com_inspecao: int = 0
    competencias_integras: int = 0
    taxa_integridade: float | None = None
    rows_total: int = 0
    rows_media: float | None = None
    duplicidades_grupos_total: int = 0
    duplicidades_linhas_redundantes_total: int = 0
    duplicidades_rows_involved_total: int = 0
    missing_total: int = 0
    taxa_missing_global: float | None = None
    checks_falhos_total: dict[str, int] = Field(default_factory=dict)


class QualidadeResponse(_Modelo):
    """Resposta de ``GET /api/qualidade``.

    A partir da Fase 8 inclui o registro avaliado de indicadores de qualidade e
    a visão por coluna. Os campos anteriores permanecem inalterados para não
    quebrar consumidores existentes.
    """

    resumo_global: QualidadeGlobal
    missing_por_coluna: list[MissingColunaGlobal] = Field(default_factory=list)
    competencias: list[QualidadeCompetencia] = Field(default_factory=list)
    competencias_sem_inspecao: list[str] = Field(default_factory=list)
    indicadores: list[IndicadorAvaliado] = Field(default_factory=list)
    colunas: list[ColunaQualidade] = Field(default_factory=list)
    avisos: list[str] = Field(default_factory=list)


class ProblemDetail(_Modelo):
    """Formato único de erro (problem details, ARCHITECTURE §11.4)."""

    tipo: str
    titulo: str
    detalhe: str
    campo: str | None = None
    correlation_id: str


# ===========================================================================
# Analíticos (Fase 4) — envelope de proveniência obrigatório (D019, §10.3)
# ===========================================================================
# Todos os valores monetários saem como string decimal: ``DECIMAL`` do DuckDB
# é serializado sem passar por float, preservando centavos. Rotas agregadas
# (resumo, serie, distribuicao, concentracao, composicao) **não** têm campos
# ``nome``/``matricula``; apenas o ranking é a porta detalhada (D023).


class EnvelopeConjunto(_Modelo):
    """Conjunto de folha que define o recorte (D026/D046/D049)."""

    id: str
    versao: int


class Envelope(_Modelo):
    """Proveniência mínima de toda resposta analítica (D019)."""

    fontes: list[str] = Field(
        description="Arquivos oficiais que alimentam o recorte (ex.: ArquivoTC202610.csv)."
    )
    competencias: list[str] = Field(description="Competências incluídas, em ordem crescente.")
    conjunto: EnvelopeConjunto | None = Field(
        default=None,
        description="Conjunto de folha do recorte; null quando a rota cruza conjuntos.",
    )
    etl_run_ids: list[str] = Field(description="Builds publicados que alimentam o recorte.")
    gerado_em: str
    filtros: dict[str, Any] = Field(default_factory=dict)
    limitacoes: list[str] = Field(default_factory=list)


class CorrecaoInfo(_Modelo):
    """Correção monetária aplicada à resposta (nominal por padrão).

    ``tipo="real"`` só aparece quando a série oficial do IPCA foi encontrada
    para todas as competências monetárias do recorte. A ausência da série não
    impede a resposta: o resultado volta nominal com ``observacao`` explicando
    o motivo e um aviso na lista ``avisos``.
    """

    tipo: Literal["nominal", "real"]
    serie: str | None = None
    referencia: str | None = None
    fonte: str | None = None
    obtido_em: str | None = None
    sha256: str | None = None
    observacao: str | None = None


class ResumoResponse(_Modelo):
    """``GET /api/analytics/resumo`` — agregados de uma competência."""

    competencia: str
    registros: int
    matriculas_distintas: int
    soma_bruto: str
    soma_liquido: str
    media_bruta: str
    mediana_bruta: str | None
    p75_bruta: str | None
    p90_bruta: str | None
    p95_bruta: str | None
    p99_bruta: str | None
    minimo_bruto: str | None
    maximo_bruto: str | None
    registros_liquido_negativo: int
    registros_chave_multipla: int
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class SeriePonto(_Modelo):
    """Um ponto da série histórica; ``valor`` é inteiro ou string monetária."""

    competencia: str
    valor: int | str


class SerieResponse(_Modelo):
    """``GET /api/analytics/serie`` — série por competência e conjunto."""

    metrica: str
    pontos: list[SeriePonto]
    correcao: CorrecaoInfo
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class FaixaDistribuicao(_Modelo):
    """Contagem de registros dentro de uma faixa de valor bruto."""

    rotulo: str
    minimo: str | None = None
    maximo: str | None = None
    registros: int
    participacao: float


class PercentisDistribuicao(_Modelo):
    """Percentis do valor bruto (quantile_cont do DuckDB)."""

    p10: str | None
    p25: str | None
    p50: str | None
    p75: str | None
    p90: str | None
    p95: str | None
    p99: str | None


class DistribuicaoResponse(_Modelo):
    """``GET /api/analytics/distribuicao`` — faixas de valor e percentis."""

    faixas: list[FaixaDistribuicao]
    percentis: PercentisDistribuicao
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class RankingItem(_Modelo):
    """Registro individual do ranking — **porta detalhada** (D023)."""

    posicao: int
    nome: str
    matricula: str
    sigla_ua: str
    tipo_folha: str
    valor_bruto: str
    valor_liquido: str
    registros_na_chave: int


class RankingResponse(_Modelo):
    """``GET /api/analytics/ranking`` - porta detalhada, uso estritamente local."""

    itens: list[RankingItem]
    total: int = 0
    offset: int = 0
    limite: int = 0
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class RegistroDetalhadoItem(_Modelo):
    """Registro individual genérico de recortes detalhados (D023).

    Usado por concentração e supersalários; cada linha é um registro de
    pagamento, nunca uma pessoa consolidada.
    """

    posicao: int
    nome: str
    matricula: str
    sigla_ua: str
    tipo_folha: str
    valor_bruto: str
    valor_liquido: str
    registros_na_chave: int


class ConcentracaoRegistrosResponse(_Modelo):
    """``GET /api/analytics/concentracao/registros`` - porta detalhada (D023)."""

    competencia: str
    recorte: Literal["top1", "top5", "top10"]
    percentil: int
    limiar: str | None
    total: int
    n_registros_base: int
    offset: int
    limite: int
    itens: list[RegistroDetalhadoItem]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class LorenzPonto(_Modelo):
    """Ponto da curva de Lorenz (fração da população × fração da renda)."""

    fracao_populacao: float
    fracao_renda: float


class ConcentracaoResponse(_Modelo):
    """``GET /api/analytics/concentracao`` — unidade: registro de pagamento.

    ``top*_pct`` é **participação populacional** (registros com valor bruto
    acima do percentil 99/95/90). ``*_registros_pct`` são as métricas antigas de
    maiores registros individuais, mantidas separadas para não haver ambiguidade.
    """

    base: Literal["registros"]
    rotulo_semantica: Literal["participacao_populacional"]
    n: int = Field(description="Registros na base do cálculo (n_registros_base).")
    n_registros_base: int = Field(description="Registros de pagamento no recorte.")
    top1_pct: float = Field(description="Participação dos registros >= p99 na soma bruta.")
    top5_pct: float = Field(description="Participação dos registros >= p95 na soma bruta.")
    top10_pct: float = Field(description="Participação dos registros >= p90 na soma bruta.")
    n_registros_top1: int = Field(description="Registros incluídos em top1_pct (>= p99).")
    n_registros_top5: int = Field(description="Registros incluídos em top5_pct (>= p95).")
    n_registros_top10: int = Field(description="Registros incluídos em top10_pct (>= p90).")
    maior_registro_pct: float = Field(description="Maior registro individual / soma bruta.")
    top5_registros_pct: float = Field(description="5 maiores registros / soma bruta.")
    top10_registros_pct: float = Field(description="10 maiores registros / soma bruta.")
    gini: float
    lorenz: list[LorenzPonto]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class ComposicaoTipo(_Modelo):
    """Participação de um tipo de folha na competência."""

    tipo_folha: str
    registros: int
    soma_bruto: str
    participacao: float
    conjunto_id: str | None = None


class ComposicaoResponse(_Modelo):
    """``GET /api/analytics/composicao`` — todos os tipos, com o conjunto de cada um."""

    tipos: list[ComposicaoTipo]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class EvolucaoTipoSerie(_Modelo):
    """Série de um tipo de folha."""

    tipo_folha: str
    pontos: list[SeriePonto]


class EvolucaoTipoResponse(_Modelo):
    """``GET /api/analytics/evolucao-tipo`` — comparação entre tipos."""

    series: list[EvolucaoTipoSerie]
    correcao: CorrecaoInfo
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


# ===========================================================================
# Recorte por órgão/área — `mapeamento_ua@1` (D053)
# ===========================================================================
# O mapeamento é por prefixo de `SIGLA_UA`, versionado e com confiança
# explícita. Nenhum modelo abaixo expõe nome ou matrícula.


class MapeamentoInfo(_Modelo):
    """Identificador e versão do mapeamento aplicado ao recorte."""

    id: str = Field(description="Identificador fixo do mapeamento (mapeamento_ua).")
    versao: str = Field(description="Versão publicada do mapeamento.")


class OrgaoItem(_Modelo):
    """Agregado de um órgão na competência (grão: registro de pagamento).

    ``orgao`` é o nome do órgão, nunca nome de pessoa. ``matriculas_distintas``
    conta valores distintos de ``matricula`` no órgão e não identifica pessoa.
    """

    orgao_id: str
    orgao: str
    area: str
    confianca: str = Field(description="Confiança do mapeamento: alta, media ou baixa.")
    inferida: bool = Field(description="True quando a classificação é inferida, não factual.")
    registros: int
    matriculas_distintas: int
    soma_bruto: str = Field(description="Soma do valor bruto como string decimal.")
    participacao: float = Field(
        description="Fração da soma bruta da competência no conjunto (0 a 1)."
    )


class CoberturaMapeamento(_Modelo):
    """Cobertura do mapeamento em registros da competência.

    Os quatro recortes são mutuamente exclusivos e somam ``registros_total``.
    ``inferido`` reúne as classificações de área marcadas com ``inferida=true``
    (prefixos ``E`` e ``S``), que nunca são fato documentado.
    """

    mapeado_alta: int
    mapeado_media: int
    inferido: int
    nao_mapeado: int
    registros_total: int


class OrgaosResponse(_Modelo):
    """``GET /api/analytics/orgaos`` — recorte por órgão e cobertura do mapeamento.

    Órgãos sem prefixo documentado aparecem como um único item
    ``orgao_id="NAO-MAPEADO"``; nada é escondido. A ordem é por registros
    decrescente.
    """

    competencia: str
    orgaos: list[OrgaoItem]
    cobertura: CoberturaMapeamento
    mapeamento: MapeamentoInfo
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class EvolucaoOrgaoSerie(_Modelo):
    """Série de um órgão no período; ``pontos`` vazio quando não há dados."""

    orgao_id: str
    orgao: str
    area: str
    inferida: bool
    pontos: list[SeriePonto]


class EvolucaoOrgaoResponse(_Modelo):
    """``GET /api/analytics/evolucao-orgao`` — séries paralelas de até 5 órgãos."""

    series: list[EvolucaoOrgaoSerie]
    correcao: CorrecaoInfo
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


# ===========================================================================
# Analíticos (Fase 6) — supersalários, anomalias, teto e perfil (D019/D023)
# ===========================================================================


class SupersalarioFaixa(_Modelo):
    """Faixa absoluta de valor bruto em ``GET /api/analytics/supersalarios``.

    ``limite`` é o piso da faixa (inclusivo): ``valor_bruto >= limite``. A
    faixa é um filtro analítico, nunca um limite jurídico.
    """

    limite: str = Field(description="Piso inclusivo da faixa, como string decimal.")
    rotulo: str
    registros: int
    matriculas_distintas: int
    soma_bruto: str
    participacao_registros: float = Field(
        description="Registros da faixa / registros da competência no conjunto (0 a 1)."
    )
    participacao_soma: float = Field(
        description="Soma bruta da faixa / soma bruta da competência no conjunto (0 a 1)."
    )


class SupersalarioTipo(_Modelo):
    """Distribuição por tipo de folha acima da menor faixa (``faixa_base``)."""

    tipo_folha: str
    registros: int
    matriculas_distintas: int
    soma_bruto: str


class RecorrenciaFaixa(_Modelo):
    """Quantidade de matrículas que ficaram acima da faixa base em N competências."""

    vezes: int
    matriculas: int


class Recorrencia(_Modelo):
    """Recorrência agregada na série inteira do conjunto.

    A distribuição conta apenas matrículas que ficaram acima de ``faixa_base``
    em **pelo menos uma** competência; ``vezes`` é o número de competências
    distintas. Nenhuma matrícula é exposta.
    """

    faixa_base: str
    distribuicao: list[RecorrenciaFaixa]
    maximo: int
    matriculas_acima_alguma_vez: int = 0


class SupersalariosResponse(_Modelo):
    """``GET /api/analytics/supersalarios`` - faixas e recorrência agregadas."""

    competencia: str
    faixas: list[SupersalarioFaixa]
    por_tipo: list[SupersalarioTipo]
    recorrencia: Recorrencia
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class SupersalariosRegistrosRequest(_Modelo):
    """Corpo de ``POST /api/analytics/supersalarios/registros`` (porta detalhada).

    O termo de busca viaja no corpo JSON para não aparecer em URL/query string.
    """

    competencia: str
    conjunto: str | None = None
    piso: str
    area: str | None = None
    tipo_folha: str | None = None
    busca: str | None = None
    ordem: str = "bruto"
    offset: int = 0
    limite: int = 50


class SupersalariosRegistrosResponse(_Modelo):
    """``POST /api/analytics/supersalarios/registros`` - porta detalhada (D023)."""

    competencia: str
    piso: str
    total: int
    total_matriculas_distintas: int
    offset: int
    limite: int
    itens: list[RegistroDetalhadoItem]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class AnomaliaReferencia(_Modelo):
    """Referência estatística usada para marcar os outliers."""

    n: int
    limite_inferior: str | None
    limite_superior: str | None
    q1: str | None = None
    q3: str | None = None
    iqr: str | None = None
    media: str | None = None
    desvio_padrao: str | None = None
    desvio_tipo: Literal["populacional"] = "populacional"


class AnomaliaPorTipo(_Modelo):
    """Registros e outliers de um tipo de folha."""

    tipo_folha: str
    registros: int
    outliers: int


class AnomaliaFaixaValor(_Modelo):
    """Faixa analítica fixa de valor bruto, com contagem de outliers dentro dela."""

    rotulo: str
    registros: int
    outliers: int


class AnomaliasResponse(_Modelo):
    """``GET /api/analytics/anomalias`` — outliers estatísticos agregados.

    ``outliers`` soma as duas caudas; ``outliers_inferiores`` e
    ``outliers_superiores`` são expostos para que nenhuma cauda seja omitida.
    Outlier **não** é irregularidade.
    """

    metodo: Literal["iqr", "zscore"]
    limiar: float
    referencia: AnomaliaReferencia
    total_registros: int
    outliers: int
    outliers_inferiores: int
    outliers_superiores: int
    taxa: float
    por_tipo: list[AnomaliaPorTipo]
    faixas_valor: list[AnomaliaFaixaValor]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class AnomaliaRegistroItem(_Modelo):
    """Registro individual marcado - **porta detalhada** (D023)."""

    posicao: int
    nome: str
    matricula: str
    sigla_ua: str
    tipo_folha: str
    valor_bruto: str
    valor_liquido: str = "0.00"
    registros_na_chave: int
    criterio: Literal["iqr_acima", "iqr_abaixo", "zscore_acima", "zscore_abaixo"]
    limite_aplicado: str
    desvio: str = Field(description="Distância absoluta além do limite aplicado.")


class AnomaliasRegistrosResponse(_Modelo):
    """``GET /api/analytics/anomalias/registros`` - porta detalhada, uso local."""

    metodo: Literal["iqr", "zscore"]
    limiar: float
    total_outliers: int
    retornados: int
    offset: int = 0
    limite: int = 0
    ordem: str = "desvio"
    itens: list[AnomaliaRegistroItem]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class TetoInfo(_Modelo):
    """Valor do teto aplicável à competência e sua vigência."""

    valor: str
    vigencia_inicio: str
    vigencia_fim: str | None
    norma: str
    confianca: str
    valor_presumido: bool


class TetoClassificacao(_Modelo):
    """Classificação indicativa por valor bruto e sinal de desconto de teto.

    As categorias **podem se sobrepor**: ``acima_do_teto`` e
    ``com_desconto_excedente_teto`` não são mutuamente exclusivas.
    ``dentro`` é o resto (nem acima do teto nem com desconto excedente).
    """

    total: int
    acima_do_teto: int
    com_desconto_excedente_teto: int
    acima_e_com_desconto: int = 0
    dentro: int


class TetoPorTipo(_Modelo):
    """Classificação indicativa por tipo de folha."""

    tipo_folha: str
    registros: int
    acima_do_teto: int
    com_desconto_excedente_teto: int
    dentro: int


class TetoResponse(_Modelo):
    """``GET /api/analytics/teto`` — comparação indicativa com o teto municipal.

    A base é ``valor_bruto``. A fonte não informa quais parcelas compõem o
    teto; a classificação nunca é conclusão jurídica.
    """

    competencia: str
    teto: TetoInfo
    base_utilizada: Literal["valor_bruto"]
    classificacao: TetoClassificacao
    por_tipo: list[TetoPorTipo]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class PerfilVinculo(_Modelo):
    """Vínculo observado (agrupamento por ``sigla_ua``), não consolidado."""

    sigla_ua: str
    primeira: str
    ultima: str
    competencias: int
    tipos: list[str]


class PerfilSerieItem(_Modelo):
    """Um registro de pagamento do histórico da matrícula."""

    competencia: str
    tipo_folha: str
    sigla_ua: str
    valor_bruto: str
    valor_liquido: str
    registros_na_chave: int


class PerfilResumo(_Modelo):
    """Resumo do histórico selecionado da matrícula."""

    registros: int
    competencias_presentes: int
    primeira: str
    ultima: str
    bruto_total: str
    liquido_total: str
    media_bruta: str
    mediana_bruta: str | None
    maximo_bruto: str


class PerfilPosicao(_Modelo):
    """Posição do maior registro da matrícula na última competência observada.

    A posição é por **registro de pagamento** (valor bruto), não por pessoa.
    Empates compartilham a mesma posição.
    """

    competencia: str
    posicao: int
    total: int
    valor: str


class PerfilResponse(_Modelo):
    """``GET /api/analytics/perfil`` - porta detalhada, uso estritamente local."""

    matricula: str
    nome: str | None = Field(
        default=None,
        description="Nome observado mais recente da matrícula; pode variar entre competências.",
    )
    nomes_observados: list[str] = Field(default_factory=list)
    vinculos: list[PerfilVinculo]
    serie: list[PerfilSerieItem]
    resumo: PerfilResumo
    posicao: PerfilPosicao
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


# ===========================================================================
# Fase 6 (2ª entrega) — comparação contextual, linha do tempo e IPCA
# ===========================================================================
# A comparação devolve apenas agregados do grupo de referência; nunca nomes ou
# matrículas de terceiros. Grupos menores que ``k`` têm as estatísticas
# suprimidas para não sugerir conclusões sobre amostras minúsculas.


class ComparacaoAlvo(_Modelo):
    """Registro de referência da matrícula na competência comparada."""

    valor: str = Field(description="Maior registro da matrícula na métrica escolhida.")
    posicao: int | None = Field(
        default=None, description="Posição entre registros do grupo; null se suprimida."
    )
    total: int = Field(description="Registros do grupo na competência.")
    percentil: float | None = Field(
        default=None,
        description="Percentual (0-100) de registros do grupo com valor <= alvo.",
    )
    registros: int = Field(description="Registros da matrícula na competência.")
    agregacao: Literal["maior_registro_da_matricula"] = "maior_registro_da_matricula"


class ComparacaoGrupo(_Modelo):
    """Agregados do grupo de referência (nunca linhas individuais)."""

    tipo: Literal["orgao", "area", "geral"]
    id: str
    rotulo: str
    unidade: Literal["registro_pagamento"] = "registro_pagamento"
    n_registros: int
    n_matriculas: int
    soma: str | None = None
    media: str | None = None
    mediana: str | None = None
    p25: str | None = None
    p75: str | None = None
    p90: str | None = None
    p95: str | None = None
    minimo: str | None = None
    maximo: str | None = None


class ComparacaoDiferencas(_Modelo):
    """Diferença do alvo em relação à mediana do grupo."""

    absoluta: str | None = None
    percentual: float | None = None


class ComparacaoResponse(_Modelo):
    """``GET /api/analytics/comparacao`` — contexto de um registro."""

    matricula: str
    competencia: str
    metrica: Literal["bruto", "liquido"]
    alvo: ComparacaoAlvo
    grupo: ComparacaoGrupo
    referencia: Literal["mediana"] = "mediana"
    diferencas: ComparacaoDiferencas | None = None
    suficiente: bool
    k_minimo: int
    motivo_insuficiencia: Literal["grupo_menor_que_k"] | None = None
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


class TimelineJanela(_Modelo):
    """Janela observada da matrícula (sem inferir admissão/desligamento)."""

    primeira: str
    ultima: str
    competencias_observadas: int
    meses_no_intervalo: int
    meses_ausentes: int
    limite_competencias: int


class TimelineResumo(_Modelo):
    """Contagens de eventos observados; não são conclusões funcionais."""

    mudancas_unidade: int
    mudancas_tipo_folha: int
    lacunas: int
    variacoes_acima_limiar: int
    competencias_com_multiplos_vinculos: int


class TimelineEvento(_Modelo):
    """Evento observacional da linha do tempo."""

    tipo: Literal[
        "primeira_observacao",
        "ultima_observacao",
        "mudanca_unidade",
        "mudanca_tipo_folha",
        "lacuna",
        "variacao_remuneratoria",
        "multiplos_vinculos",
    ]
    competencia: str
    valor_bruto: str | None = None
    valor_liquido: str | None = None
    registros: int = 0
    variacao_pct: float | None = None
    ausentes: list[str] = Field(default_factory=list)
    unidades: list[str] = Field(default_factory=list)
    tipos_folha: list[str] = Field(default_factory=list)
    unidades_anteriores: list[str] = Field(default_factory=list)
    unidades_atuais: list[str] = Field(default_factory=list)
    tipos_folha_anteriores: list[str] = Field(default_factory=list)
    tipos_folha_atuais: list[str] = Field(default_factory=list)


class TimelineResponse(_Modelo):
    """``GET /api/analytics/timeline`` — eventos observados de uma matrícula."""

    matricula: str
    janela: TimelineJanela
    resumo: TimelineResumo
    eventos: list[TimelineEvento]
    envelope: Envelope
    avisos: list[str] = Field(default_factory=list)


# ===========================================================================
# Configurações operacionais versionadas (início da spec §17)
# ===========================================================================


class ConfigFaixasResponse(_Modelo):
    """Faixas analíticas configuradas, com origem e versão."""

    chave: Literal["faixas_remuneracao"] = "faixas_remuneracao"
    faixas: list[str]
    versao: int
    origem: Literal["padrao", "configurado"]
    updated_at: str | None = None


class ConfigFaixasRequest(_Modelo):
    """Corpo do ``PUT /api/configuracoes/faixas`` (decimal como texto)."""

    faixas: list[Annotated[str, StringConstraints(max_length=32)]] = Field(
        min_length=1,
        max_length=10,
        description="Valores crescentes em reais, como texto decimal.",
    )
