# METHODOLOGY.md — Metodologia dos indicadores

> Atualizado em 2026-12-17. Este documento é derivado do registro
> versionado em `src/riotransparencia/analytics/indicators.py`. A fonte de
> verdade é o código; a interface consulta `GET /api/indicadores`.

## 1. Princípios

1. **Fato, indicador e hipótese são camadas distintas.** Um valor alto, um
   outlier ou uma possível extrapolação de teto não são, por si, irregularidade.
2. **Todo indicador declara o conjunto de folha.** Não existe indicador
   analítico sem `conjunto_id@versao` (ou declaração explícita de que não se
   aplica).
3. **Duplicidades não são removidas.** Elas são preservadas no Parquet e
   tratadas pela política declarada (`preservar` ou `consolidar`).
4. **Nenhum score arbitrário.** Quando há score, a fórmula, a base e as
   limitações são explícitas. Quando não há dado suficiente, o status é
   `nao_avaliavel`.
5. **Privacidade.** Nenhum indicador agregado expõe nome, matrícula ou valor
   individual. Ranking, perfil, comparação, timeline, anomalias detalhadas,
   concentração detalhada e supersalários detalhados são portas detalhadas
   (D023), com `Cache-Control: no-store`; nenhuma delas alimenta o Copilot ou
   as exportações agregadas.

## 2. Conjuntos de folha

| Conjunto | Versão | Status | Definição |
| --- | ---: | --- | --- |
| `folha_mensal` | 1 | aprovado | `TIPO_FOLHA = 'NORMAL'` (D046) |
| `complementos` | 1 | proposto | `TIPO_FOLHA != 'NORMAL'` (partição por exclusão, D049) |

`complementos@1` não afirma que os tipos tenham a mesma natureza; garante
apenas que nenhum registro fique fora de um conjunto nomeado. A promoção para
`aprovado` depende de validação do usuário.

## 3. Registro de indicadores

| ID | Versão | Nível | Categoria | Conjunto | Política de duplicidade | IPCA |
| --- | ---: | --- | --- | --- | --- | --- |
| `base.resumo` | 1 | competência | analítico | `folha_mensal@1` | consolidar | nominal |
| `base.serie` | 1 | competência | analítico | `folha_mensal@1` | consolidar | nominal ou real |
| `base.distribuicao` | 1 | competência | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.ranking` | 1 | registro | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.concentracao` | 1 | análise | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.composicao` | 1 | competência | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.evolucao_tipo` | 1 | competência | analítico | `folha_mensal@1` | consolidar | nominal ou real |
| `base.orgaos` | 1 | competência | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.evolucao_orgao` | 1 | competência | analítico | `folha_mensal@1` | consolidar | nominal ou real |
| `base.supersalarios` | 1 | análise | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.anomalias` | 1 | análise | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.teto` | 1 | análise | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.perfil` | 1 | registro | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.comparacao` | 1 | análise | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `base.timeline` | 1 | análise | analítico | `folha_mensal@1` | consolidar | não se aplica |
| `qualidade.integridade_arquivo` | 1 | arquivo | qualidade | — | não se aplica | não se aplica |
| `qualidade.completude` | 1 | coluna | qualidade | — | não se aplica | não se aplica |
| `qualidade.unicidade` | 1 | registro | qualidade | — | preservar | não se aplica |
| `qualidade.consistencia` | 1 | registro | qualidade | `folha_mensal@1` | preservar | não se aplica |
| `qualidade.atualidade` | 1 | competência | qualidade | — | não se aplica | não se aplica |
| `qualidade.estabilidade_schema` | 1 | competência | qualidade | — | não se aplica | não se aplica |
| `qualidade.cobertura_historica` | 1 | competência | qualidade | — | não se aplica | não se aplica |

As fórmulas completas e as limitações de cada item estão em
`GET /api/indicadores` e em `GET /api/indicadores/{id}`. A interface
`#/indicadores` consome esse registro.

## 4. Métodos analíticos

### 4.1 Resumo, série e evolução

Agregações de `count(*)`, `count(distinct matricula)`, `sum(valor_bruto)` e
`sum(valor_liquido)` por competência, tipo de folha ou órgão. A política
`consolidar` usa um registro por grupo de duplicidade exata para evitar soma
inflada; o Parquet não é alterado.

### 4.2 Distribuição e faixas

As faixas são parâmetros de recorte versionados no SQLite
(`GET/PUT /api/configuracoes/faixas`). Elas **não** são limites jurídicos.
Cada alteração incrementa a versão e atualiza o timestamp.

### 4.3 Concentração

Participação do 1% e 10% mais bem remunerados, curva de Lorenz e índice de
Gini. A unidade é o **registro/pagamento**, não a pessoa: uma matrícula pode
ter vários registros e vínculos. Portanto, concentração de pagamentos não é
sinônimo de desigualdade entre indivíduos.

`GET /api/analytics/concentracao` aceita `area` opcional do `mapeamento_ua@1`
(com marcação de classificação inferida quando aplicável). A porta detalhada
`GET /api/analytics/concentracao/registros` reutiliza exatamente os limiares
p99/p95/p90 (`quantile_cont`) e retorna registros com `valor_bruto >= limiar`,
incluindo empates inteiros; paginação/ordenação no servidor. O limiar é
informado na resposta e não constitui conclusão sobre pessoas.

### 4.4 Anomalias e recortes detalhados

- **IQR:** outlier se `valor > Q3 + 1,5·IQR` ou `valor < Q1 − 1,5·IQR`;
- **z-score:** outlier se `|z| > limiar` (padrão 3).

Ambos são diagnósticos estatísticos. Não provam erro, ilegalidade ou
irregularidade. O método e o limiar aparecem na resposta.

Os recortes detalhados (ranking, anomalias, concentração e supersalários) são
paginados no servidor (`limite` máximo 500 e `offset`), com ordenação por
dicionário fechado (`bruto`, `liquido`, `nome`, `unidade`, `tipo_folha` e
sentidos inversos; anomalias incluem `desvio` como padrão) e desempate por
`source_line`. Em supersalários, a busca livre é recebida por `POST` em corpo
JSON e não é ecoada em metadados nem persistida pelo frontend.

### 4.5 Teto constitucional

A tabela de vigência usa o subsídio do Prefeito (CF art. 37, XI, EC 41/2003):

| Vigência | Valor |
| --- | ---: |
| até 13/12/2023 | R$ 31.914,03 |
| a partir de 13/12/2023 | R$ 33.828,87 |
| a partir de 02/2024 | R$ 35.743,71 |
| a partir de 02/2025 | R$ 37.658,61 |
| 2026 | R$ 37.658,61 (presumido, confiança média) |

A fonte não permite determinar a natureza de cada parcela. Por isso, o
resultado é **inconclusivo** quanto à extrapolação. `DESCONTOS EXCEDENTE DE
TETO` é um desconto reportado, não o valor do teto.

### 4.6 Comparação contextual

Compara uma remuneração com um grupo (`orgao`, `area` ou `geral`) e mostra
mediana, média, percentis, posição e diferenças. Grupos com menos de `k`
registros **ou** menos de `k` matrículas distintas (padrão 5) têm estatísticas
suprimidas (`suficiente=false`). A comparação é observacional: não controla
cargo, função ou situação funcional.

### 4.7 Linha do tempo

Compara competências consecutivas observadas para uma matrícula: mudanças de
unidade, tipo de folha, lacunas e variações acima de limiar. **Ausência de
registro não é desligamento confirmado.**

### 4.8 IPCA

Correção monetária opcional pelo número-índice do IPCA (SIDRA 1737, variável
2266), com série local versionada por SHA-256. O fator é calculado em consulta
e o mês de referência é declarado. Quando a série não está disponível, a
resposta cai para nominal com aviso.

### 4.9 Órgãos e áreas

`SIGLA_UA` é texto livre. O mapeamento `mapeamento_ua@1` é **próprio e não
oficial**, com confiança e evidência por prefixo. Classificações inferidas são
sinalizadas na interface. "Não classificado" reúne unidades sem evidência
documental; não é uma área oficial.

## 5. Indicadores de qualidade

| Indicador | Definição | Fórmula |
| --- | --- | --- |
| Integridade do arquivo | Competências com inspeção íntegra | `integridade_ok=true / com inspeção` |
| Completude | Células não ausentes | `1 − missing_total / (registros × colunas)` |
| Unicidade de linha | Linhas não redundantes | `1 − linhas_redundantes / registros` |
| Consistência contábil | `bruto − descontos = líquido` | `conferem / registros` no recorte publicado |
| Atualidade | Distância da última competência | dias desde o primeiro dia do mês de referência |
| Estabilidade do schema | Competências com o schema dominante | `com schema dominante / com inspeção` |
| Cobertura histórica | Meses presentes no intervalo | `meses presentes / meses esperados` |

Nenhum desses indicadores é uma "nota" única. Cada um tem status, contagem,
referência e limitação. O painel `#/qualidade` mostra o conjunto; o registro
completo está em `#/indicadores`.

## 6. Limitações gerais

- A fonte não tem cargo, categoria, função, situação funcional, data de
  admissão ou rubricas individuais.
- `MATRICULA` é identificador da folha, não prova de pessoa natural.
- `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` não é chave única; a identidade do
  registro é física (`competencia`, `arquivo_sha256`, `source_line`).
- `bruto − descontos = líquido` não fecha em parte dos registros; o desvio é
  diagnóstico e não é corrigido.
- `TIPO_FOLHA` não tem dicionário oficial e pode estar truncado em 20
  caracteres.
- A fonte substitui arquivos antigos sem changelog; o SHA-256 e o
  versionamento preservam a rastreabilidade.

## 7. Rio Copilot

O Copilot é um assistente **opcional e local** que interpreta a pergunta e
escolhe ferramentas de consulta agregada. O backend calcula; o modelo não
calcula valores financeiros e não recebe dados individuais.

Ferramentas disponíveis: `resumo_folha`, `serie_folha`, `orgaos_resumo`,
`anomalias_resumo`, `teto_resumo`, `concentracao_resumo`, `composicao_resumo`,
`qualidade_indicadores`, `fonte_status`, `listar_indicadores` e
`obter_indicador`.

Regras: endpoint local por padrão; desligado por padrão; sem SQL; sem escrita;
sem ranking/perfil/comparação/timeline; histórico limitado; resposta cita
competência, conjunto e limitações.

## 8. Como Auditar

1. `GET /api/indicadores` — registro versionado.
2. `GET /api/qualidade` — indicadores avaliados e visão por coluna.
3. `GET /api/etl/auditoria` — runs do ETL e conferência da publicação.
4. `GET /api/linhagem?competencia=AAAAMM` — cadeia física da competência.
5. `GET /api/dicionario` — campos, tipos, transformações e limitações.

Toda resposta agregada carrega o envelope de proveniência quando aplicável.
