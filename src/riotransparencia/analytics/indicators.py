"""Registro versionado de indicadores do Rio Transparência.

Cada indicador é descrito por um :class:`IndicadorSpec` imutável. O registro é a
fonte única para:

- ``GET /api/indicadores`` (documentação viva consumida pela interface);
- ``docs/METHODOLOGY.md`` (as seções de metodologia são derivadas daqui);
- a validação de que todo indicador declara conjunto de folha, política de
  duplicidade, tratamento de IPCA e limitações.

Regras (ARCHITECTURE §10.4):

- ``id@versao`` é imutável; qualquer mudança de fórmula/critério cria nova
  versão;
- todo indicador analítico declara um ``conjunto`` de folha ou explicita que
  não depende dele;
- indicador não é conclusão: valores elevados, anomalias e teto são
  diagnósticos, nunca prova de irregularidade.

Privacidade: este módulo contém apenas metadados (nomes de campos, fórmulas e
limitações). Nenhum valor, nome ou matrícula aparece aqui.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Nivel = Literal[
    "arquivo",
    "competencia",
    "coluna",
    "registro",
    "indicador",
    "analise",
]
Categoria = Literal["metadado", "analitico", "qualidade", "investigacao"]
PoliticaDuplicidade = Literal["preservar", "consolidar", "nao_aplicavel"]
TratamentoIpca = Literal["nominal", "nominal_ou_real", "nao_aplicavel"]

REGISTRO_ID = "indicadores_rio"
REGISTRO_VERSAO = 1


@dataclass(frozen=True)
class IndicadorSpec:
    """Especificação imutável de um indicador."""

    id: str
    versao: int
    titulo: str
    descricao: str
    nivel: Nivel
    categoria: Categoria
    unidade: str
    formula: str
    conjunto: str | None
    politica_duplicidade: PoliticaDuplicidade
    tratamento_ipca: TratamentoIpca
    limitacoes: tuple[str, ...] = field(default_factory=tuple)
    fonte: str = "fonte oficial"
    rotas: tuple[str, ...] = field(default_factory=tuple)

    @property
    def chave(self) -> str:
        """Identificador estável ``id@versao``."""
        return f"{self.id}@{self.versao}"

    def como_dict(self) -> dict:
        """Representação serializável (sem dados pessoais)."""
        return {
            "id": self.id,
            "versao": self.versao,
            "chave": self.chave,
            "titulo": self.titulo,
            "descricao": self.descricao,
            "nivel": self.nivel,
            "categoria": self.categoria,
            "unidade": self.unidade,
            "formula": self.formula,
            "conjunto": self.conjunto,
            "politica_duplicidade": self.politica_duplicidade,
            "tratamento_ipca": self.tratamento_ipca,
            "limitacoes": list(self.limitacoes),
            "fonte": self.fonte,
            "rotas": list(self.rotas),
        }


_LIMITACAO_CONJUNTO = (
    "Depende do conjunto de folha versionado; somar tipos de naturezas "
    "diferentes sem declarar o conjunto não é permitido."
)
_LIMITACAO_DUPLICIDADE = (
    "Duplicidades exatas são preservadas no Parquet; a política declarada "
    "apenas define como a métrica as trata."
)
_LIMITACAO_OBSERVACIONAL = (
    "Observacional: não controla cargo, função, jornada ou situação funcional "
    "porque a fonte não fornece esses campos."
)
_LIMITACAO_AGREGADO = (
    "Resultado agregado; grupos pequenos podem ser suprimidos para evitar "
    "reidentificação."
)

INDICADORES: tuple[IndicadorSpec, ...] = (
    IndicadorSpec(
        id="base.resumo",
        versao=1,
        titulo="Resumo da folha",
        descricao="Contagem de registros, matrículas distintas e somas de bruto/líquido no recorte.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$ e registros",
        formula="count(*), count(distinct matricula), sum(valor_bruto), sum(valor_liquido)",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nominal",
        limitacoes=(_LIMITACAO_CONJUNTO, _LIMITACAO_DUPLICIDADE, _LIMITACAO_OBSERVACIONAL),
        rotas=("/api/analytics/resumo",),
    ),
    IndicadorSpec(
        id="base.serie",
        versao=1,
        titulo="Série temporal da folha",
        descricao="Evolução mensal de registros e somas, com correção opcional pelo IPCA.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$ e registros",
        formula="agregação por competência de count(*) e sum(valor_*)",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nominal_ou_real",
        limitacoes=(_LIMITACAO_CONJUNTO, _LIMITACAO_DUPLICIDADE, _LIMITACAO_OBSERVACIONAL),
        rotas=("/api/analytics/serie",),
    ),
    IndicadorSpec(
        id="base.distribuicao",
        versao=1,
        titulo="Distribuição por faixas",
        descricao="Contagem e soma por faixas configuráveis de remuneração.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$ e registros",
        formula="bucket por faixas versionadas + count(*) + sum(valor_bruto)",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
            "As faixas são parâmetros de recorte, não limites jurídicos.",
            _LIMITACAO_OBSERVACIONAL,
        ),
        rotas=("/api/analytics/distribuicao",),
    ),
    IndicadorSpec(
        id="base.ranking",
        versao=1,
        titulo="Ranking de remunerações",
        descricao="Maiores valores no recorte; porta detalhada com nome e matrícula.",
        nivel="registro",
        categoria="analitico",
        unidade="R$",
        formula="ordenação por valor bruto ou líquido, limite configurável",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
            _LIMITACAO_OBSERVACIONAL,
            "Porta detalhada (D023): exige ação explícita do usuário local.",
        ),
        rotas=("/api/analytics/ranking",),
    ),
    IndicadorSpec(
        id="base.concentracao",
        versao=1,
        titulo="Concentração remuneratória",
        descricao="Participação do 1% e 10% mais bem remunerados, Gini e curva de Lorenz.",
        nivel="analise",
        categoria="analitico",
        unidade="% e índice",
        formula="participação acumulada por ordem de valor; Gini sobre valores positivos",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
            ("Concentração de pagamentos não é desigualdade entre pessoas: uma "
            "matrícula pode ter vários registros e vínculos."),
            _LIMITACAO_OBSERVACIONAL,
        ),
        rotas=("/api/analytics/concentracao",),
    ),
    IndicadorSpec(
        id="base.composicao",
        versao=1,
        titulo="Composição bruta",
        descricao="Participação de bruto, descontos e líquido nos totais do recorte.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$ e %",
        formula="sum de cada coluna monetária e participação no bruto",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
            ("A fonte não fornece rubricas individuais; a composição é limitada "
            "aos seis totais oficiais."),
            ("bruto − descontos = líquido não fecha em parte dos registros; o "
            "desvio é diagnóstico e não é corrigido."),
        ),
        rotas=("/api/analytics/composicao",),
    ),
    IndicadorSpec(
        id="base.evolucao_tipo",
        versao=1,
        titulo="Evolução por tipo de folha",
        descricao="Série mensal por TIPO_FOLHA, com correção opcional pelo IPCA.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$",
        formula="agregação por competência e tipo_folha",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nominal_ou_real",
        limitacoes=(
            _LIMITACAO_CONJUNTO,
            ("Sem dicionário oficial, TIPO_FOLHA é domínio aberto e pode estar "
            "truncado em 20 caracteres na origem."),
            _LIMITACAO_DUPLICIDADE,
        ),
        rotas=("/api/analytics/evolucao-tipo",),
    ),
    IndicadorSpec(
        id="base.orgaos",
        versao=1,
        titulo="Resumo por órgão/área",
        descricao="Contagens e somas por órgão do mapeamento_ua@1, com confiança declarada.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$ e registros",
        formula="agregação por orgao/area do mapeamento versionado",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            ("O mapeamento SIGLA_UA → órgão/área é próprio e não oficial; "
            "classificações inferidas são sinalizadas."),
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
        ),
        rotas=("/api/analytics/orgaos",),
    ),
    IndicadorSpec(
        id="base.evolucao_orgao",
        versao=1,
        titulo="Evolução por órgão",
        descricao="Série mensal por órgão, com correção opcional pelo IPCA.",
        nivel="competencia",
        categoria="analitico",
        unidade="R$",
        formula="agregação por competência e orgao do mapeamento versionado",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nominal_ou_real",
        limitacoes=(
            "O mapeamento SIGLA_UA → órgão/área é próprio e não oficial.",
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
        ),
        rotas=("/api/analytics/evolucao-orgao",),
    ),
    IndicadorSpec(
        id="base.supersalarios",
        versao=1,
        titulo="Remunerações acima das faixas",
        descricao="Registros acima das faixas configuráveis, com contagem por faixa.",
        nivel="analise",
        categoria="analitico",
        unidade="R$ e registros",
        formula="comparação com faixas versionadas; contagem por faixa",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            "Faixa alta não prova irregularidade; é apenas um recorte de análise.",
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
            _LIMITACAO_OBSERVACIONAL,
        ),
        rotas=("/api/analytics/supersalarios",),
    ),
    IndicadorSpec(
        id="base.anomalias",
        versao=1,
        titulo="Anomalias estatísticas",
        descricao="Outliers por IQR ou z-score, com critério e limiar explícitos.",
        nivel="analise",
        categoria="analitico",
        unidade="R$ e registros",
        formula="IQR: valor > Q3 + 1,5·IQR ou < Q1 − 1,5·IQR; z-score: |z| > limiar",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            ("Outlier estatístico não é irregularidade nem erro; é um convite à "
            "verificação contextual."),
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
            _LIMITACAO_OBSERVACIONAL,
        ),
        rotas=("/api/analytics/anomalias", "/api/analytics/anomalias/registros"),
    ),
    IndicadorSpec(
        id="base.teto",
        versao=1,
        titulo="Teto constitucional",
        descricao="Comparação com o subsídio do Prefeito por vigência; inconclusivo quando a natureza da parcela não é determinável.",
        nivel="analise",
        categoria="analitico",
        unidade="R$ e registros",
        formula="valor bruto comparado à tabela de vigência do teto municipal",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            ("A natureza das parcelas não é determinável pela fonte; o resultado "
            "é inconclusivo quanto à extrapolação, não uma conclusão jurídica."),
            "DESCONTOS EXCEDENTE DE TETO é um desconto reportado, não o teto.",
            _LIMITACAO_CONJUNTO,
            _LIMITACAO_DUPLICIDADE,
        ),
        rotas=("/api/analytics/teto",),
    ),
    IndicadorSpec(
        id="base.perfil",
        versao=1,
        titulo="Perfil individual",
        descricao="Histórico observado de uma matrícula no conjunto, com valores por competência.",
        nivel="registro",
        categoria="analitico",
        unidade="R$",
        formula="seleção por matrícula e agregação por competência",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            "Matrícula é identificador da folha, não prova de pessoa natural.",
            "Ausência de registro não é desligamento.",
            _LIMITACAO_CONJUNTO,
            "Porta detalhada (D023): exige ação explícita do usuário local.",
        ),
        rotas=("/api/analytics/perfil",),
    ),
    IndicadorSpec(
        id="base.comparacao",
        versao=1,
        titulo="Comparação contextual",
        descricao="Posição de uma remuneração frente a grupo de referência, com supressão por k.",
        nivel="analise",
        categoria="analitico",
        unidade="R$ e percentis",
        formula="percentis e diferenças vs mediana; grupos com menos de k registros ou matrículas são suprimidos",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            _LIMITACAO_OBSERVACIONAL,
            "Grupos pequenos são suprimidos para evitar reidentificação.",
            _LIMITACAO_CONJUNTO,
        ),
        rotas=("/api/analytics/comparacao",),
    ),
    IndicadorSpec(
        id="base.timeline",
        versao=1,
        titulo="Linha do tempo observacional",
        descricao="Mudanças de unidade/tipo de folha, lacunas e variações acima de limiar.",
        nivel="analise",
        categoria="analitico",
        unidade="eventos",
        formula="comparação entre competências consecutivas observadas",
        conjunto="folha_mensal@1",
        politica_duplicidade="consolidar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            "Ausência de registro não é desligamento confirmado.",
            _LIMITACAO_OBSERVACIONAL,
            _LIMITACAO_CONJUNTO,
        ),
        rotas=("/api/analytics/timeline",),
    ),
    IndicadorSpec(
        id="qualidade.integridade_arquivo",
        versao=1,
        titulo="Integridade do arquivo",
        descricao="Proporção de competências cuja inspeção passou em todas as checagens de estrutura, encoding e hash.",
        nivel="arquivo",
        categoria="qualidade",
        unidade="proporção",
        formula="competências com integrity_ok=true / competências com inspeção",
        conjunto=None,
        politica_duplicidade="nao_aplicavel",
        tratamento_ipca="nao_aplicavel",
        limitacoes=("Integridade de arquivo não mede qualidade semântica do dado.",),
        rotas=("/api/qualidade",),
    ),
    IndicadorSpec(
        id="qualidade.completude",
        versao=1,
        titulo="Completude",
        descricao="Proporção de células não ausentes nas colunas inspecionadas.",
        nivel="coluna",
        categoria="qualidade",
        unidade="proporção",
        formula="1 − (missing_total / (registros × colunas avaliadas))",
        conjunto=None,
        politica_duplicidade="nao_aplicavel",
        tratamento_ipca="nao_aplicavel",
        limitacoes=("Valor ausente não é preenchido nem inferido.",),
        rotas=("/api/qualidade",),
    ),
    IndicadorSpec(
        id="qualidade.unicidade",
        versao=1,
        titulo="Unicidade de linha",
        descricao="Proporção de linhas que não são duplicidades exatas de outra linha.",
        nivel="registro",
        categoria="qualidade",
        unidade="proporção",
        formula="1 − (linhas redundantes / registros inspecionados)",
        conjunto=None,
        politica_duplicidade="preservar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            "Duplicidade exata é preservada; a métrica mede, não remove.",
            ("A fonte não permite decidir se excedentes de chave são pagamentos "
            "distintos ou repetição."),
        ),
        rotas=("/api/qualidade",),
    ),
    IndicadorSpec(
        id="qualidade.consistencia",
        versao=1,
        titulo="Consistência contábil",
        descricao="Proporção de registros em que bruto − descontos = líquido no recorte publicado.",
        nivel="registro",
        categoria="qualidade",
        unidade="proporção",
        formula="registros com liquido_confere / registros do recorte",
        conjunto="folha_mensal@1",
        politica_duplicidade="preservar",
        tratamento_ipca="nao_aplicavel",
        limitacoes=(
            "O desvio é diagnóstico; nenhum valor é corrigido.",
            "A identidade pode não fechar por desenho da fonte, não por erro do ETL.",
        ),
        rotas=("/api/qualidade",),
    ),
    IndicadorSpec(
        id="qualidade.atualidade",
        versao=1,
        titulo="Atualidade da base",
        descricao="Dias desde a competência mais recente e lacunas na janela observada.",
        nivel="competencia",
        categoria="qualidade",
        unidade="dias e meses",
        formula="data de referência − última competência; lacunas entre mínimo e máximo",
        conjunto=None,
        politica_duplicidade="nao_aplicavel",
        tratamento_ipca="nao_aplicavel",
        limitacoes=("A fonte publica em ritmo próprio; atraso não é falha do ETL.",),
        rotas=("/api/qualidade",),
    ),
    IndicadorSpec(
        id="qualidade.estabilidade_schema",
        versao=1,
        titulo="Estabilidade do schema",
        descricao="Proporção de competências com o mesmo conjunto de colunas da moda.",
        nivel="competencia",
        categoria="qualidade",
        unidade="proporção",
        formula="competências com colunas idênticas ao schema dominante / competências com inspeção",
        conjunto=None,
        politica_duplicidade="nao_aplicavel",
        tratamento_ipca="nao_aplicavel",
        limitacoes=("Mudança de schema é sinalizada, nunca normalizada em silêncio.",),
        rotas=("/api/qualidade",),
    ),
    IndicadorSpec(
        id="qualidade.cobertura_historica",
        versao=1,
        titulo="Cobertura histórica",
        descricao="Proporção de meses presentes entre a competência mínima e a máxima.",
        nivel="competencia",
        categoria="qualidade",
        unidade="proporção",
        formula="meses presentes / meses esperados no intervalo",
        conjunto=None,
        politica_duplicidade="nao_aplicavel",
        tratamento_ipca="nao_aplicavel",
        limitacoes=("Cobertura mede presença de arquivo, não continuidade de vínculo.",),
        rotas=("/api/qualidade",),
    ),
)

_POR_ID: dict[str, IndicadorSpec] = {spec.id: spec for spec in INDICADORES}


def listar() -> tuple[IndicadorSpec, ...]:
    """Todos os indicadores do registro, em ordem estável."""
    return INDICADORES


def obter(indicador_id: str) -> IndicadorSpec | None:
    """Busca por ``id`` ou ``id@versao``."""
    chave = indicador_id.strip()
    if "@" in chave:
        chave = chave.split("@", 1)[0]
    return _POR_ID.get(chave)


def como_dict() -> dict:
    """Registro completo serializável."""
    return {
        "registro": {"id": REGISTRO_ID, "versao": REGISTRO_VERSAO},
        "total": len(INDICADORES),
        "indicadores": [spec.como_dict() for spec in INDICADORES],
    }


__all__ = [
    "INDICADORES",
    "REGISTRO_ID",
    "REGISTRO_VERSAO",
    "IndicadorSpec",
    "como_dict",
    "listar",
    "obter",
]
