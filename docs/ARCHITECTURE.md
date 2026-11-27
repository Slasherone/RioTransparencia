# ARCHITECTURE.md — Arquitetura de dados e software do Rio Transparência

> **Status:** proposta de arquitetura, 2026-11-26. Derivada dos fatos verificados em
> `docs/DATA_SOURCES.md` e das decisões D001–D011 de `docs/DECISION_LOG.md`.
> **Nada neste documento está implementado.** Ele descreve o desenho a executar nas
> Fases 3–9. O modelo conceitual e físico detalhado está em `docs/DATA_MODEL.md`.
>
> **Revisão de 2026-11-26:** incorpora as medições de unicidade de chave, identidade
> contábil e normalização de rótulos (`DATA_SOURCES.md` §6.1–6.3).
>
> Convenção de leitura usada em todo o documento:
> - **[FATO]** — verificado contra a fonte ou contra os arquivos reais (referência em
>   `DATA_SOURCES.md`).
> - **[HIPÓTESE]** — precisa de verificação na Fase 3 antes de virar regra.
> - **[DECISÃO]** — escolha de arquitetura justificada aqui e proposta ao DECISION_LOG
>   na seção 23.
>
> **Privacidade:** este documento não contém linhas, nomes, matrículas ou valores
> individuais. Só metadados agregados e nomes de colunas.

---

## 1. Contexto e princípios

### 1.1 O que a fonte entrega (fatos que condicionam a arquitetura)

- **[FATO]** Fonte: catálogo público em `jeap.rio.gov.br/contrachequeapi/transparencia`,
  CSVs `ArquivoTC<YYYYMM>.csv` em `contrachequedoc.rio.gov.br`.
- **[FATO]** 10 colunas fixas, cp1252, `;`, CRLF, sem quoting (2 aspas soltas por arquivo),
  sem coluna de competência. Schema idêntico em 202111 e 202610.
- **[FATO]** Uma linha = registro de pagamento de uma matrícula, em uma unidade
  administrativa, para um tipo de folha, na competência. Não é pessoa, não é vínculo e não é
  pagamento consolidado.
- **[FATO]** `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` **não é chave única**: 1.013 (202111) e
  1.574 (202610) linhas excedentes. A identidade do registro é física:
  `(competência, SHA-256 do arquivo, linha de origem)`.
- **[FATO]** Não existem cargo, categoria, função, situação funcional, data de admissão
  nem rubricas individuais. Existem 6 totais monetários e 2 textos de domínio aberto
  (`TIPO_FOLHA`, `SIGLA_UA`).
- **[FATO]** A identidade contábil `bruto − descontos = líquido` **não se verifica** em
  68,25% (202111) e 32,77% (202610) das linhas; o desvio é sempre negativo
  (`DATA_SOURCES.md` §6.2). Bruto, líquido e cada desconto são valores oficiais
  independentes.
- **[FATO]** `TIPO_FOLHA` sobrepõe populações: somar todas as linhas agrega folhas de
  naturezas diferentes (`DATA_SOURCES.md` §6).
- **[FATO]** `SIGLA_UA` não tem variantes triviais de caixa/espaço (a normalização não
  altera a contagem distinta); `TIPO_FOLHA` tem 3 (202111) e 5 (202610) valores com
  exatamente 20 caracteres, compatíveis com truncamento na origem (`DATA_SOURCES.md` §6.3).
- **[FATO]** A fonte substitui arquivos antigos sem changelog (dias 7/12/20), e a janela
  publicada é deslizante. Já existe versionamento por SHA-256 na Fase 2.
- **[FATO]** 70 competências previstas (202101–202610, D010), o que resulta em
  **[estimativa]** ~18 milhões de linhas na base analítica.

### 1.2 O que o sistema é e o que não é

É um pipeline **local, determinístico e auditável**: baixa → preserva → normaliza → modela
→ consulta → apresenta, com proveniência ponta a ponta.

Não é:
- um inferidor de vínculo empregatício, cargo ou situação funcional (a fonte não os tem);
- um mecanismo de acusação (valor alto ≠ irregularidade);
- um sistema que aceita SQL arbitrário de usuário ou de IA;
- um sistema que envia dados pessoais para fora da máquina.

### 1.3 Princípios que geram consequências arquiteturais diretas

| Princípio | Consequência neste desenho |
| --- | --- |
| Bruto imutável | `data/raw/` só recebe arquivos novos; versões anteriores vão para `versions/` |
| Transformação reproduzível | staging e Parquet são derivados puros de `(raw, sha256, versão do ETL)` |
| Nunca descartar em silêncio | duplicidades e anomalias viram **flags**, não exclusões |
| Não inventar campo | módulos declaram limitação em vez de aproximar cargo/categoria |
| Proveniência até o gráfico | toda resposta analítica carrega um envelope de proveniência |
| Separação fato/interpretação | indicador ≠ anomalia ≠ alerta ≠ hipótese (camadas distintas) |
| Local por padrão | DuckDB + Parquet em disco; nenhuma nuvem obrigatória |

---

## 2. Visão geral em camadas

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ 0. FONTE (externa)                                                           │
│    catálogo HTML + ArquivoTC<YYYYMM>.csv                                     │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ ingest: catálogo, download retomável, SHA-256
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ 1. BRUTO IMUTÁVEL        data/raw/<ano>/<mês>/ArquivoTC<YYYYMM>.csv          │
│                          data/raw/<ano>/<mês>/versions/…                     │
│    + inspeção            data/metadata/inspection_*.json                     │
│    + registro operacional SQLite: files, download_history, file_versions     │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ etl.parse (cp1252→UTF-8, quote_char=None, parsing estrito)
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ 2. TRATADO / STAGING     data/processed/staging/competencia=YYYYMM/          │
│                          sha=<sha8>/registros.parquet                        │
│    1 linha de origem = 1 linha; texto original + valores tipados + linhagem  │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ etl.build (flags, duplicidade, reconciliação)
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ 3. ANALÍTICO (Parquet)   data/parquet/fact_pagamento/competencia=YYYYMM/     │
│                          run=<etl_run_id>/data.parquet                       │
│                          + manifest.json                                     │
│                          data/parquet/_meta/competencia/data.parquet         │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ db.duckdb_session: views (sem cópia)
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ 4. SEMÂNTICO             views DuckDB + conjuntos de folha + mapeamentos     │
│                          + série IPCA + especificações de indicadores        │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ analytics: consultas parametrizadas
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ 5. SERVIÇO               FastAPI /api/v1  (Pydantic, sem SQL em rota)        │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ HTTP local
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ 6. APRESENTAÇÃO          web/ (HTML/CSS/JS + ECharts + Tabulator)            │
└──────────────────────────────────────────────────────────────────────────────┘

  ORTOGONAL: SQLite operacional (data/operacional.sqlite3)
             investigações, evidências, regras, alertas, runs de ETL, registros
```

### 2.1 Tabela das camadas

| # | Camada | Artefato | Formato / local | Mutabilidade | Quem escreve | Quem lê |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Bruto | CSV oficial | cp1252, `data/raw/` | imutável (só acrescenta versões) | `ingest` | `etl`, `ingest`, investigações |
| 1b | Inspeção | relatório de schema/qualidade | JSON, `data/metadata/` | imutável | `ingest` | `etl`, API de qualidade |
| 2 | Staging | registros 1:1 | Parquet UTF-8, `data/processed/` | reconstruível | `etl` | `etl` |
| 3 | Analítico | fato + meta | Parquet, `data/parquet/` | versionado por run (append-only) | `etl` | DuckDB |
| 4 | Semântico | views, conjuntos, mapeamentos, IPCA | SQL + CSV/JSON versionados | versionado com o código/config | `db`, `analytics` | `analytics` |
| 5 | Serviço | API HTTP | JSON | — | `api` | `web` |
| 6 | UI | páginas e gráficos | `web/` estático | versionado com o código | frontend | navegador |
| — | Operacional | estado, investigações | SQLite | transacional | `ingest`, `etl`, `api` | todos |

---

## 3. Fluxo ponta a ponta

### 3.1 Coleta e processamento

1. `ingest catalog` — lê o HTML, valida `AAAAMM`, grava catálogo datado + `catalog_latest.json`.
2. `ingest update` — HEAD + GET condicional; baixa só o que é novo/mudou; SHA-256; versões.
3. `ingest inspect` — encoding, delimitador, EOL, estrutura, schema, nulos, padrões,
   duplicidades e integridade; grava `inspection_<YYYYMM>.json`.
4. `etl reconcile` — para cada competência com `files.sha256` conhecido, verifica se existe
   build publicado para aquele SHA. Se não, agenda.
5. `etl parse` — raw → staging (UTF-8, `quote_char=None`, parsing estrito, fail-closed).
6. `etl build` — staging → fato Parquet + flags + duplicidade + reconciliação.
7. `etl validate` — invariantes e totais; grava relatório de qualidade.
8. `etl publish` — grava manifest, snapshot `_meta`, registra no SQLite; publica o ponteiro.
9. `api` — consulta via DuckDB sob demanda; respostas com envelope de proveniência.
10. `web` — consome a API; nunca lê arquivos.

### 3.2 Regra de ouro da publicação

> O estado publicado é definido por **um único artefato pequeno e substituível de forma
> atômica**: `data/parquet/_meta/competencia/data.parquet` (70 linhas). Enquanto ele não
> muda, leitores veem a versão anterior mesmo que exista um diretório de run novo no disco.

Isso resolve o problema de concorrência entre ETL e API sem transação distribuída.

---

## 4. Fronteiras e contratos dos pacotes

### 4.1 Direção de dependências (sem ciclos)

```text
core  ◄── tudo
db    ◄── ingest, etl, analytics, api
ingest ◄── etl (somente leitura do registro), api (status)
etl   ──► db, core          (nunca é importado por analytics/api em produção)
analytics ──► db, core      (não importa api nem etl)
api   ──► analytics, db, core
web   ──► api (HTTP apenas)
```

Exceção documentada: `etl` precisa do SHA vigente de cada competência. Hoje esse dado está
em `ingest.registry`. Contrato permitido: `etl` importa **apenas funções de leitura**
(`get_file_by_competencia`, `list_files`). Se o pacote `ingest` crescer, o registro deve
migrar para `db/repositories/` (dívida registrada, não bloqueante).

### 4.2 Limites por pacote

| Pacote | Pode ler | Pode escrever | Expõe | Nunca faz |
| --- | --- | --- | --- | --- |
| `core` | env, `.env` | nada | `Settings`, logging, hashing, escrita atômica, erros tipados | regra de dados; acesso a rede |
| `ingest` | HTTP da fonte, `data/raw/`, SQLite | `raw/`, `versions/`, `metadata/inspection_*.json`, catálogos, tabelas `files`/`file_versions`/`download_history` | catálogo, download, inspeção, registro | gerar Parquet analítico; normalizar valores |
| `etl` | `raw/`, staging, inspeções, SQLite (`files`) | `processed/staging/`, `parquet/`, `parquet_archive/`, manifests, tabelas `etl_runs`/`parquet_builds`/`quality_reports`/`change_events` | fato, meta, relatórios de qualidade | baixar da fonte; servir consultas |
| `db` | SQLite, Parquet (via views) | DDL/migrações SQLite | conexões, sessão DuckDB, views, repositórios | regra de negócio; cálculo de indicador |
| `analytics` | views DuckDB, mappings, IPCA, SQLite (leitura) | nada (cache opcional e explicitamente marcado) | indicadores determinísticos e tipados | HTTP; SQL vindo de usuário/IA |
| `api` | `analytics`, `db` | SQLite (investigações, regras, favoritos) | HTTP `/api/v1` | SQL; cálculo financeiro; leitura de arquivo |
| `web` | HTTP | nada | UI | acesso a arquivos, banco ou Parquet |

### 4.3 Contratos formais (assinaturas propostas)

`etl` (novo pacote, Fase 3):

```python
# etl/parse.py
def parse_competencia(
    *, competencia: str, raw_path: Path, sha256: str, out_root: Path
) -> ParseResult: ...

@dataclass(frozen=True)
class ParseResult:
    competencia: str
    sha256: str
    staging_path: Path
    rows_in: int
    rows_out: int
    warnings: tuple[str, ...]
    errors: tuple[str, ...]
    schema_fingerprint: str      # hash das colunas + tipos + encoding detectado
    duration_ms: int
    # erro de invariante => exceção ParseInvariantError, nada é publicado
```

```python
# etl/build.py
def build_competencia(
    *, competencia: str, staging: ParseResult, out_root: Path,
    layout_version: int, etl_version: str
) -> BuildResult: ...

@dataclass(frozen=True)
class BuildResult:
    competencia: str
    etl_run_id: str
    parquet_path: Path
    parquet_sha256: str
    content_fingerprint: str
    rows: int
    duplicate_groups: int
    duplicate_extra_rows: int
```

```python
# etl/publish.py
def publish(conn, build: BuildResult, *, source_origin: str) -> PublishResult: ...
# grava manifest + snapshot _meta + registros SQLite, nessa ordem, com escrita atômica
```

```python
# etl/run.py  (única porta de entrada pública do pacote)
def reconcile(*, competencias: list[str] | None = None, rebuild: bool = False) -> RunReport: ...
```

`analytics`:

```python
@dataclass(frozen=True)
class IndicadorSpec:
    id: str                      # ex.: "folha.resumo"
    versao: int
    titulo: str
    nivel: Literal["registro", "vinculo", "matricula", "institucional"]
    conjunto_folha: str          # "folha_mensal@1"
    politica_duplicidade: Literal["preservar", "consolidar"]
    correcao_permitida: bool
    formula_ref: str             # âncora em METHODOLOGY.md
    limitacoes: tuple[str, ...]

def executar(spec: IndicadorSpec, params: BaseModel) -> ResultadoIndicador: ...
```

O resultado sempre é `(dados, proveniencia)`; ver §10.3.

### 4.4 Regras antiacoplamento

1. Nenhuma rota FastAPI monta SQL. Rota → serviço → view.
2. Nenhum módulo fora de `etl` escreve em `data/parquet/`.
3. Nenhum módulo fora de `ingest` escreve em `data/raw/`.
4. `analytics` não conhece caminho de arquivo: recebe a sessão DuckDB já com as views.
5. `web` não conhece esquema de tabela: só contratos JSON versionados.
6. Configuração por `Settings` (`RIO_*`); nenhum caminho hardcoded.

---

## 5. Camada bruta: imutabilidade e versionamento por SHA-256

### 5.1 Layout

```text
data/raw/<ano>/<mês>/ArquivoTC<YYYYMM>.csv              # versão vigente
data/raw/<ano>/<mês>/versions/ArquivoTC<YYYYMM>.<sha8>.<timestamp>.csv
```

Regras:
- o arquivo em `raw/` é o **vigente**; qualquer substituição anterior fica em `versions/`;
- nenhum processo reescreve um CSV existente; só copia (versiona) e grava o novo;
- `sha256` é calculado durante o stream e verificado contra `Content-Length`;
- `ETag` e `Last-Modified` são armazenados para acelerar a checagem, mas **a decisão de
  mudança é do SHA-256** (ETag de IIS nem sempre é content-hash).

### 5.2 O que falta hoje e é pré-requisito do ETL

**[LACUNA]** `files` guarda apenas o estado atual (path/sha). Ao substituir uma versão, o
SHA anterior deixa de existir no banco — só o nome do arquivo em `versions/`. Isso impede
responder "qual SHA gerou este Parquet?" depois de duas atualizações.

**Proposta (não implementada):**

```sql
CREATE TABLE file_versions (
    id             INTEGER PRIMARY KEY,
    competencia    TEXT NOT NULL,
    sha256         TEXT NOT NULL,
    path           TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    etag           TEXT,
    last_modified  TEXT,
    source_origin  TEXT NOT NULL,   -- catalogo | fora_janela | manual
    collected_at   TEXT NOT NULL,
    superseded_at  TEXT,            -- NULL = vigente
    UNIQUE (sha256)
);

ALTER TABLE files ADD COLUMN source_origin TEXT;  -- migração aditiva
```

`files` continua sendo o ponteiro de estado atual; `file_versions` é o histórico imutável.
`download_history` continua registrando tentativas (inclusive as que não baixaram nada).

### 5.3 Detecção de arquivo alterado na fonte

`update` compara o SHA-256 obtido com `files.sha256`:

| Situação | Ação |
| --- | --- |
| SHA igual | `status='unchanged'`; nenhum download de corpo (304) |
| SHA novo, competência já conhecida | move vigente para `versions/`, insere em `file_versions`, atualiza `files`, emite `change_event` com `origem='fonte'` |
| Competência nova | baixa, insere em `files`/`file_versions` com `source_origin` |
| Falha de rede | `download_history` com erro; `files` inalterado |

O ETL **não** é acionado diretamente pelo ingest: ele reconcilia estado (`files.sha256` vs
`_meta`). Isso torna o pipeline resiliente a execuções parciais e a reprocessamentos manuais.

---

## 6. Camada tratada (staging)

### 6.1 Por que existe uma camada intermediária

Separar **parsing** (encoding, quoting, formato monetário) de **modelagem** (flags,
duplicidade, reconciliação) permite:

- reprocessar o modelo sem reler 1,5 GB de cp1252;
- auditar a decisão de parsing (texto original ao lado do valor tipado);
- comparar duas leituras do mesmo arquivo sem ambiguidade;
- falhar cedo quando a fonte mudar formato.

### 6.2 Layout e chave de conteúdo

```text
data/processed/staging/competencia=YYYYMM/sha=<sha8>/registros.parquet
```

- o diretório é **endereçado pelo conteúdo**: SHA novo ⇒ diretório novo ⇒ nada é sobrescrito;
- staging antigo é reconstruível e pode ser coletado (GC) após a publicação do build que o
  usou, respeitando `RIO_KEEP_STAGING` (padrão: manter o último por competência);
- staging **não** é fonte de verdade analítica: a verdade é `raw` + código.

### 6.3 Invariantes (fail-closed)

A competência inteira falha — nada é publicado — se qualquer invariante quebrar:

1. encoding decodifica em `cp1252` estrito;
2. exatamente 10 campos por linha;
3. `rows_in` == linhas físicas − 1 (cabeçalho) == contagem da varredura em bytes;
4. as 6 colunas monetárias casam `^\d+,\d{2}$` em 100% das linhas;
5. `MATRICULA` é inteiro em 100% das linhas;
6. nomes das 10 colunas idênticos ao schema canônico (ordem incluída).

Violação ⇒ `ParseInvariantError`, run `failed`, competência não publicada, alerta na UI.
Nunca `null` silencioso, nunca `truncate_ragged_lines` (D008).

> **[FATO — medido]** A identidade contábil
> `bruto − (previdência + IR + outros + teto) = líquido` **não se verifica**: falha em
> 68,25% (202111) e 32,77% (202610) das linhas; o desvio é sempre negativo (o líquido é
> maior ou igual a bruto − descontos) e chega a valores elevados — maior diferença absoluta
> R$ 104.028,06 (202111) e R$ 213.359,32 (202610), mediana de R$ 654,26 e R$ 2.164,46 na
> parcela divergente. Controle de sanidade: nas
> linhas sem nenhum desconto a identidade fecha em 100%, o que confirma que o parsing está
> correto e que o resíduo é do dado (`DATA_SOURCES.md` §6.2).
>
> Consequência: **não é invariante e não bloqueia publicação**. É uma checagem diagnóstica.
> Bruto, líquido e cada desconto são valores oficiais independentes; nenhum é derivado do
> outro e nenhum é "corrigido". O desvio é calculado em consulta
> (`valor_bruto − desc_prev − desc_ir − outros_desc − desc_teto − valor_liquido`) e resumido
> no relatório de qualidade. Nenhum indicador pode "fechar" a conta somando descontos sem
> declarar que a soma **não** reproduz o líquido.

---

## 7. Camada analítica em Parquet

### 7.1 Decisão de layout

**Escolha:** um dataset `fact_pagamento`, particionado por competência em diretórios, com
**um arquivo por run publicado**, e builds imutáveis.

```text
data/parquet/fact_pagamento/competencia=YYYYMM/run=<etl_run_id>/data.parquet
data/parquet/fact_pagamento/competencia=YYYYMM/run=<etl_run_id>/manifest.json
data/parquet/_meta/competencia/data.parquet      # ponteiro: 1 linha por competência
data/parquet/_meta/manifests/<etl_run_id>.json
```

Parâmetros do arquivo:

| Parâmetro | Valor | Motivo |
| --- | --- | --- |
| Compressão | `zstd` nível 3 | melhor razão/velocidade para dados mistos; leitura rápida |
| Row group | ~128k linhas (padrão) | 2–3 row groups por competência; estatísticas úteis |
| Ordem física | ordem de origem (`source_line` crescente) | torna `source_line` delta-comprimível, verificável e base da identidade do registro |
| Partição | `competencia` em diretório **e** em coluna | poda por path e por estatística; camponês e explícito |
| Hive partitioning | **desligado** | evita conflito entre coluna materializada e coluna de partição |
| Dicionário | automático | `tipo_folha`, `sigla_ua`, `arquivo_sha256`, `etl_run_id` são de baixa cardinalidade |

**Tamanho estimado [hipótese]:** 5–10 MB por competência, 0,4–0,8 GB para as 70. Será medido
na Fase 3; se algum arquivo passar de ~200 MB, o ajuste é `row_group_size`, não reparticionar.

### 7.2 Por que não um único arquivo (ou partição por ano)

| Alternativa | Problema |
| --- | --- |
| 1 arquivo com 18 M linhas | qualquer correção de uma competência reescreve tudo; janela de inconsistência grande; rollback caro |
| Partição por ano | a unidade de mudança na fonte é a **competência**; um ano = 12 arquivos reescritos |
| Partição por mês/dia | não existe outra dimensão temporal no grão; cria fragmentação sem ganho |
| Sem partição, só `competencia` como coluna | funciona, mas perde poda por path e o rollback por competência |

O particionamento por competência alinha o **custo de escrita** com a **unidade de
versionamento** da fonte. 70 arquivos por dataset é uma ordem de grandeza confortável para
o DuckDB (ele lê dezenas de milhares de arquivos sem dificuldade).

### 7.3 Builds imutáveis em vez de sobrescrita

Cada build vai para `run=<etl_run_id>/` e nunca é alterado depois de publicado. A troca de
versão é um **ponteiro** em `_meta/competencia`. Vantagens:

- publicação atômica (substituir um arquivo de 70 linhas);
- rollback trivial (voltar o ponteiro);
- histórico de build sem cópia manual;
- no Windows, não é preciso sobrescrever um arquivo que o DuckDB pode estar lendo
  (evita `PermissionError` de arquivo aberto).

O run anterior permanece em disco durante uma janela de graça e depois vai para
`data/parquet_archive/competencia=YYYYMM/<etl_run_id>/` ou é removido, conforme §9.6.

### 7.4 Evolução de schema

Regra: **mudanças aditivas apenas** — novas colunas anuláveis. `read_parquet(...,
union_by_name=true)` cobre arquivos antigos e novos. Renomear, remover, mudar tipo ou
mudar semântica ⇒ incremento de `LAYOUT_VERSION` e **rebuild total** (não há migração
parcial confiável em Parquet). A regra é verificável: o build compara o schema produzido
com o schema canônico versionado e falha se houver divergência não prevista.

### 7.5 Escrita atômica e manifest

1. grava `data.parquet.tmp-<uuid>` no próprio diretório do run;
2. `fsync` + `os.replace` para `data.parquet`;
3. calcula SHA-256 do Parquet e escreve `manifest.json` (também atômico);
4. só então o `_meta` é atualizado (publicação).

`manifest.json` contém: competência, SHA-256 do CSV de origem, caminho e SHA do staging,
caminho/SHA/linhas do Parquet, `etl_version`, `layout_version`, `staging_schema_version`,
`content_fingerprint`, `created_at`, `source_origin`. É o elo auditável entre build e fonte.

---

## 8. DuckDB: views, não cópias

### 8.1 Princípio

O DuckDB **nunca** copia o fato para uma tabela. O modelo analítico é exposto por views
sobre `read_parquet`, criadas na abertura da sessão a partir de SQL versionado com o código
(`db/views.sql`). Não existe `CREATE TABLE AS SELECT` no caminho analítico.

Consequências:
- não há dois lugares com os mesmos dados (sem drift);
- atualizar o ponteiro `_meta` reflete imediatamente em todas as consultas;
- o custo de "migrar" um dado é reescrever Parquet, não sincronizar banco.

### 8.2 Views canônicas

| View | Grão | Papel |
| --- | --- | --- |
| `v_competencia` | 1 linha por competência | estado publicado (sha, run, linhas, origem) |
| `fact_pagamento` | 1 linha por registro publicado | filtro pelo ponteiro `_meta` |
| `v_tipo_folha_catalogo` | tipo × competência | domínio aberto, comprimento, truncamento |
| `v_unidade` | `sigla_ua` × competência | unidade + mapeamento vigente |
| `v_conjunto_tipo` | conjunto × tipo | membership versionada |
| `v_pagamento_conjunto` | registro | fato ⋈ conjunto declarado |
| `v_duplicidade_grupo` | grupo | membros e impacto |
| `v_vinculo_competencia` | matrícula × UA × competência | vínculo observado |
| `v_matricula_competencia` | matrícula × competência | agregação individual com flags |
| `v_ipca` | mês | série versionada |
| `v_meta_build` | run | linhagem de build |

> **Nota de implementação (2026-11-26, D051/D058).** Já existem em `etl/views.py`:
> `fact_pagamento`, `v_pagamento`, `v_chave_registro`, `v_desvio_liquido`,
> `v_folha_conjunto`, `v_unidade`, `v_vinculo_competencia` e
> `v_matricula_competencia`. As três últimas preservam
> `conjunto_id`/`conjunto_versao` no grão e **não** aplicam o mapeamento
> `SIGLA_UA → órgão` (feito no serviço, D058). `v_tipo_folha_catalogo`, `v_ipca`
> e `v_meta_build` permanecem pendentes.

`fact_pagamento` (forma conceitual):

```sql
CREATE OR REPLACE VIEW fact_pagamento AS
SELECT f.*
FROM read_parquet(
        'data/parquet/fact_pagamento/competencia=*/run=*/data.parquet',
        union_by_name   = true,
        hive_partitioning = false   -- a competência é coluna materializada, não partição hive
     ) AS f
JOIN read_parquet('data/parquet/_meta/competencia/data.parquet') AS m
  ON f.competencia = m.competencia
 AND f.etl_run_id  = m.etl_run_id;
```

O join com 70 linhas garante que runs não publicados (falhos ou em trânsito) nunca entram
no resultado, mesmo que existam no disco.

### 8.3 Macros e funções

```sql
-- identidade do registro, derivada (não armazenada)
CREATE MACRO registro_id(competencia, sha, linha)
  AS concat(competencia::VARCHAR, ':', left(sha, 8), ':', linha::VARCHAR);

-- vínculo observado (não é pessoa)
CREATE MACRO vinculo_id(matricula, sigla_ua)
  AS 'v' || substr(md5(concat(matricula::VARCHAR, chr(31), sigla_ua)), 1, 12);
```

Macros com subconsulta não são usadas: filtros de política (duplicidade, conjunto) são
resolvidos por colunas pré-computadas (`dup_primario`) ou por join com tabelas pequenas.

### 8.4 Sessão e concorrência

- Um processo FastAPI, uma conexão DuckDB de leitura compartilhada, protegida por um lock
  de thread para execução de consultas. Consultas típicas são de dezenas a centenas de ms;
  o gargalo é o ETL, que roda em **outro processo** e não usa a conexão da API.
- `SET temp_directory='data/tmp/duckdb'` e `SET memory_limit` configurável (`RIO_DUCKDB_MEMORY`)
  para permitir spill em agregações grandes.
- Alternativa descartada: uma conexão por requisição. Custo de registrar ~15 views por
  requisição é baixo, mas multiplica handles de arquivo e piora o comportamento de lock no
  Windows sem ganho mensurável para um usuário local.

### 8.5 Ponte SQLite → DuckDB

O DuckDB não deve depender da extensão `sqlite` (instalação exige rede). Para joins
analíticos com metadados, o ETL grava um **snapshot** `_meta/competencia/data.parquet`
(70 linhas) a partir do SQLite ao final de cada publicação. Regra de reconciliação: no
startup, se `_meta` e SQLite divergirem, a API falha com erro explícito e instrução de
reprocessar — nunca escolhe um dos dois em silêncio.

---

## 9. ETL: idempotência, atomicidade e reprocessamento

### 9.1 Identidade de build

```text
etl_run_id = sha256(
    competencia | arquivo_sha256 | etl_version | layout_version |
    staging_schema_version | schema_fingerprint
)[:16]
```

Propriedades:
- mesmo insumo + mesmo código ⇒ mesmo `etl_run_id` ⇒ **no-op** se o run já está publicado;
- qualquer mudança de regra que altere o resultado exige `etl_version` novo (e, portanto,
  id novo);
- o `etl_run_id` fica gravado no Parquet (coluna constante), no manifest e no SQLite.

### 9.2 Idempotência lógica, não byte a byte

Parquet não é reproduzível byte a byte (metadados do writer). Portanto o critério de
idempotência é **lógico**:

```text
content_fingerprint = sha256(
    serialização canônica de (todas as colunas de negócio, ordenadas por chave determinística)
)
```

Se o `content_fingerprint` de um build recém-gerado é igual ao do build publicado para o
mesmo SHA de origem, o build é descartado e nada é publicado. Isso garante "rodar duas
vezes não altera nada" sem depender de bytes.

### 9.3 Máquina de estados por competência

```text
sem_arquivo → baixado → inspecionado → parse_ok → build_ok → publicado
                  ↘ falha_parse ↘ falha_validacao ↘ falha_publicacao
publicado → superseded (quando a fonte muda e um novo run é publicado)
```

Estados vivem em SQLite (`parquet_builds.status`), não em arquivos-sentinela — exceto o
`.building` dentro do diretório do run, usado para detectar interrupção abrupta.

### 9.4 Passos do pipeline

| Passo | Entrada | Saída | Falha ⇒ |
| --- | --- | --- | --- |
| `parse` | raw + inspeção | staging | competência não publicada; run `failed` |
| `build` | staging | Parquet do run + manifest | idem |
| `validate` | Parquet + staging | relatório de qualidade | invariantes bloqueiam; desvio contábil, duplicidades e multiplicidade de chave são diagnósticos (`status='warn'`) |
| `diff` | build novo × build vigente | `change_event` agregado | não bloqueia |
| `publish` | manifest + `_meta` | ponteiro atualizado | rollback automático para o ponteiro anterior |

### 9.5 Matriz de reprocessamento

| Evento | Detectado por | Rebuild? | Escopo |
| --- | --- | --- | --- |
| Competência nova | `files` sem build | sim | 1 competência |
| Conteúdo igual | SHA igual / no-op | não | — |
| Arquivo substituído na fonte | SHA novo | sim | 1 competência |
| `ETL_VERSION` novo | build registry | sim | todas (ou sob demanda, por flag) |
| `LAYOUT_VERSION` novo | build registry | sim | todas, obrigatório |
| Novo mapeamento `SIGLA_UA` | versão do arquivo de mapping | não | views/indicadores |
| Novo conjunto de folha | versão do conjunto | não | indicadores |
| Série IPCA atualizada | SHA da série | não | views/indicadores |
| Corrupção detectada no Parquet | validação de leitura | sim | 1 competência |

Mapeamento, conjuntos e IPCA **não** tocam o fato: são camada semântica. Por isso uma
mudança de mapeamento não invalida números, apenas a forma de agrupá-los — e todo resultado
carrega a versão usada.

### 9.6 Diff entre versões (sem expor dados pessoais)

Antes de publicar um build que substitui outro, o ETL calcula, por competência:

- variação de linhas, de matrículas distintas e de grupos de duplicidade;
- variação de soma/contagem por `tipo_folha`;
- contagem de registros adicionados/removidos (multiset sobre a tupla de negócio,
  ignorando `source_line`);
- variação de soma por `sigla_ua` (agregado organizacional).

O resultado é gravado como JSON agregado em `change_events`. Nomes, matrículas e valores
individuais **não** entram no evento.

### 9.7 Retenção e arquivo morto

- run vigente: sempre em `data/parquet/`;
- run anterior: mantido durante `RIO_GRACE_RUNS` publicações e/ou enquanto houver
  investigação aberta que referencie aquele SHA;
- demais runs: movidos para `data/parquet_archive/competencia=YYYYMM/<etl_run_id>/`.
- `data/parquet_archive/` fica **fora** do glob das views (nunca é lido por engano).
- Remoção de diretório no Windows pode falhar se houver handle aberto; a rotina tenta
  novamente em execuções futuras e registra a pendência. Nunca apaga às cegas.

### 9.8 Concorrência e lock

- um único ETL por vez: `data/metadata/etl.lock` com PID + timestamp; lock órfão (> N horas)
  exige `--force-unlock` explícito do operador;
- ingest e ETL podem rodar em paralelo (o ingest só escreve em `raw/` e nas tabelas de coleta);
- API pode ler durante o ETL: ela só enxerga runs publicados.

### 9.9 Versionamento semântico das regras

| Versão | Muda quando | Efeito |
| --- | --- | --- |
| `STAGING_SCHEMA_VERSION` | layout do staging muda | staging antigo é descartado e refeito |
| `LAYOUT_VERSION` | layout do fato muda (colunas, tipos, partição) | rebuild total |
| `ETL_VERSION` | regra de negócio muda (flags, duplicidade, parsing) | novos runs; antigos ficam `superseded` |
| `MAPPING_VERSION` | mapeamento `SIGLA_UA` muda | não rebuilda; muda agrupamento |
| `CONJUNTO_VERSION` | definição de conjunto de folha muda | não rebuilda; muda métrica |
| `SERIE_IPCA_VERSION` | série corrigida/atualizada | não rebuilda; muda valores reais |

---

## 10. Camada semântica: indicadores e conjuntos de folha

### 10.1 O problema central

**[FATO]** `TIPO_FOLHA` tem 22–27 valores por competência, com sobreposição de matrículas, e
somar todas as linhas agrega folhas de naturezas diferentes. Portanto **nenhum número de
folha pode existir sem declarar o conjunto de tipos que o compõe**.

### 10.2 Solução: conjuntos nomeados e versionados

Um conjunto é um artefato versionado (detalhado em `DATA_MODEL.md` §7):

```json
{
  "id": "folha_mensal",
  "versao": 1,
  "status": "proposto",
  "modo_agregacao": "soma_de_pagamentos",
  "tipos_incluidos": ["NORMAL"],
  "sobreposicao_declarada": false,
  "nivel_uso": ["institucional"],
  "justificativa": "…",
  "evidencia": [{"tipo": "documento oficial", "ref": "…"}]
}
```

Regras:
- `id@versao` é imutável; mudança cria nova versão;
- todo indicador referencia um conjunto (campo obrigatório do `IndicadorSpec`);
- o conjunto aparece **na resposta**, não só na documentação;
- tipo incluído que nunca existiu na base ⇒ **erro**; tipo que não aparece em uma
  competência específica ⇒ aviso, contribuição zero (comportamento legítimo);
- `modo_agregacao` distingue:
  - `soma_de_pagamentos`: soma registros; admite tipos sobrepostos, desde que a
    sobreposição seja declarada e exibida;
  - `um_registro_por_chave`: exige conjunto mutuamente exclusivo por
    `(matrícula, competência)`; se houver mais de um registro, o resultado marca
    "múltiplos registros" em vez de somar.

### 10.3 Envelope de proveniência (contrato obrigatório)

Toda resposta analítica, de qualquer módulo, carrega:

```json
{
  "dados": "…",
  "meta": {
    "indicador": {"id": "folha.resumo", "versao": 1},
    "competencias": ["YYYYMM"],
    "conjunto_folha": {"id": "folha_mensal", "versao": 1, "tipos": ["…"], "modo": "…"},
    "mapeamento": {"id": "sigla_ua_orgao", "versao": 1, "cobertura_registros": 0.0},
    "politica_duplicidade": "consolidar",
    "duplicidades": {"grupos": 0, "linhas_extra": 0, "valor_afetado": 0.0},
    "correcao": {"tipo": "nominal"},
    "base": [{"competencia": "YYYYMM", "sha256": "…", "etl_run_id": "…"}],
    "limitacoes": ["…"],
    "gerado_em": "…"
  }
}
```

`valor_afetado` é um valor **agregado** (impacto de duplicidades naquele recorte), não um
dado individual. Sem esse envelope, o resultado não é publicável na UI nem em relatório.

### 10.4 Registro de indicadores

Cada indicador é um objeto com id estável, versão, nível, fórmula, conjunto exigido, política
de duplicidade, tratamento de IPCA e limitações. A UI expõe "metodologia" a partir do
próprio resultado, e `METHODOLOGY.md` (Fase 8) é gerado a partir desse registro — não
escrito à mão em paralelo.

---

## 11. API

### 11.1 Princípios

- prefixo `/api/v1`; versionamento explícito de contrato;
- somente leitura para dados analíticos; escrita apenas em tabelas operacionais
  (investigações, regras, favoritos);
- Pydantic em request e response; nenhum `dict` solto em rota;
- nenhum SQL em rota; nenhuma chamada a DuckDB fora de `analytics`;
- paginação obrigatória em listas; limite máximo de linhas por página;
- toda resposta analítica inclui o envelope (§10.3).

### 11.2 Superfícies previstas

| Grupo | Exemplos | Observação |
| --- | --- | --- |
| Metadados | `/competencias`, `/conjuntos`, `/mapeamentos`, `/qualidade` | mostram versões e hashes |
| Folha | `/folha/resumo`, `/folha/serie` | exigem `conjunto` |
| Rankings | `/rankings` | nível declarado (registro/vinculo/matricula) |
| Indivíduo | `/matriculas/{matricula}`, `/vinculos/{vinculo_id}` | modo detalhado |
| Comparações | `/comparacoes` | grupo mínimo obrigatório |
| Anomalias | `/anomalias` | critério + referência no payload |
| ETL | `/etl/status`, `/etl/atualizar` | atualização dispara subprocesso |
| Investigações | `/investigacoes` | SQLite |
| Exportações | `/exportacoes` | CSV/XLSX/PDF com envelope embutido |

> **Nota de implementação (2026-11-26, D059–D064).** Sob o prefixo real `/api`
> já estão publicados: `/api/analytics/comparacao` (grupo `orgao|area|geral`,
> supressão por `k`), `/api/analytics/timeline` (eventos observacionais),
> `precos=nominal|real` em `serie`, `evolucao-tipo` e `evolucao-orgao`, e
> `/api/configuracoes/faixas` (GET/PUT versionado). A migração para `/api/v1`
> continua pendente (D063).
>
> A Fase 7 adicionou `/api/investigacoes` (CRUD, comentários, evidências, documentos,
> revalidação, impactos), `/api/investigacoes/sha-atual` (SHA do build usado na
> revalidação) e `/api/investigacoes/{id}/dossie?formato=html|csv|pdf`.
> São rotas operacionais locais, sem envelope analítico; o dossiê HTML/CSV é
> gerado sem dependência externa (D065–D067).
>
> O monitoramento adicionou `/api/monitoramento/{fonte,institucional,individual,
> favoritos,regras,alertas,central}`. Regras são versionadas e alertas são
> avaliados sob demanda (D068–D070); nenhuma rota envia conteúdo para fora.

### 11.3 Fronteira de privacidade no serviço

Dois modos explícitos:

- **agregado** — usado por dashboards e pelo Rio Copilot; nenhuma linha individual;
  grupos com menos de `k` (padrão 5) registros **ou** de `k` matrículas distintas são
  suprimidos ou agregados;
- **detalhado** — rankings, perfis e exportações; retorna nomes e matrículas; só é
  alcançável por ação explícita do usuário na UI local.

O Copilot nunca recebe o modo detalhado. A API registra no log qual modo foi usado (sem
registrar os valores retornados).

### 11.4 Erros

Formato único (problem details): `tipo`, `titulo`, `detalhe`, `campo`, `correlation_id`.
Erros de proveniência (ex.: `_meta` divergente do SQLite) são 503 com instrução de
reprocessamento — nunca resultado parcial silencioso.

---

## 12. Frontend

- estático em `web/`, servido pelo FastAPI; sem build step, sem bundler;
- bibliotecas **vendorizadas** (ECharts, Tabulator) para funcionar offline;
- estado de filtros na URL (permite reproduzir uma tela e citá-la em investigação);
- cada gráfico/tabela exibe affordance "fonte e metodologia" que abre o envelope da resposta;
- nenhum cálculo financeiro no cliente: o frontend só formata;
- tela inicial: Prefeitura × Saúde (a Saúde depende da cobertura do mapeamento, que é
  exibida junto);
- estados vazios e de erro são parte do contrato (nunca "gráfico vazio" sem explicação).

---

## 13. SQLite operacional

| Tabela | Papel | Estado |
| --- | --- | --- |
| `files` | estado atual por URL | existe |
| `download_history` | tentativas de coleta | existe |
| `file_versions` | histórico de versões por SHA | **proposto** (§5.2) |
| `etl_runs` | execuções (parse/build/validate), versões, status, duração | **existe** |
| `etl_competencia` | resultado por competência: SHA do arquivo, build, linhas, status | **existe** |
| `parquet_builds` | build publicado por competência, hashes, fingerprint | **parcial**: `etl_competencia` registra o build corrente |
| `quality_reports` | ponteiro para relatório JSON + resumo | proposto |
| `change_events` | mudanças detectadas (fonte, rebuild, diff agregado) | proposto |
| `mapping_registry` | versões de mapeamento, SHA, status, aprovação | proposto |
| `conjunto_registry` | versões de conjuntos de folha | proposto |
| `indicador_registry` | especificações versionadas | proposto |
| `investigacoes` | trabalho humano: título, assunto, categoria, prioridade, status, responsável, observações, conclusões | **existe** (D065) |
| `investigacao_evidencias` | referência a competência, SHA, linha, build, critério e revalidação | **existe** (D065) |
| `investigacao_comentarios`, `investigacao_documentos`, `investigacao_historico` | comentários, metadados de documentos e trilha de alterações | **existe** (D065) |
| `configuracoes` | parâmetros versionados (faixas) | **existe** (D062) |
| `favoritos` | referências locais a matrícula/órgão para acompanhamento | **existe** (D068) |
| `regras_alerta`, `regras_alerta_historico` | regras versionadas e histórico de parâmetros | **existe** (D068/D069) |
| `alertas` | alertas gerados com critério, valor, referência e status | **existe** (D068/D069) |

Regras:
- SQLite é **transacional e operacional**, nunca armazenamento analítico;
- WAL habilitado para leitura concorrente com escrita;
- backup consistente via API de backup do SQLite (`Connection.backup`), não por cópia de
  arquivo com WAL ativo;
- toda tabela tem timestamps próprios; as tabelas de investigação usam `created_at` (e
  `updated_at` em `investigacoes`).
- Evidências de investigação **não copiam** a linha da folha: guardam competência, SHA-256 do
  arquivo, `source_line`, build e critério. A revalidação compara o SHA registrado com o build
  publicado atual (`etl_competencia`, com fallback em `files`); conclusões nunca são
  sobrescritas automaticamente.
- Dossiês são gerados localmente. HTML e CSV não dependem de biblioteca externa; PDF
  (`reportlab`) e XLSX (`openpyxl`) foram autorizados/instalados; em ambiente sem eles, a rota
  responde 503 explicativo (D067).

---

## 14. Rio Copilot (fronteira)

- opcional; desligado por padrão; endpoint local compatível com OpenAI;
- **não gera SQL**: chama ferramentas registradas (as mesmas funções de `analytics`),
  com argumentos validados por Pydantic;
- recebe apenas resultados **agregados** (modo agregado, k ≥ 5);
- não vê nomes, matrículas nem linhas;
- toda resposta do Copilot referencia o `meta` do indicador usado;
- se o endpoint for externo (não local), o sistema deve recusar por configuração, salvo
  opt-in explícito do usuário — e mesmo assim só trafegam agregados;
- logs de uso guardam pergunta, ferramenta e id de resultado — nunca o payload com dados
  pessoais.

---

## 15. Segurança, privacidade e backup

| Item | Decisão |
| --- | --- |
| Bind | `127.0.0.1` por padrão; exposição externa exige mudança explícita |
| CORS | apenas as origens locais configuradas |
| Credenciais | `.env`/ambiente; nunca no código |
| Dados pessoais | só em `data/` (fora do Git); nunca em log, prompt, relatório de agente |
| Logs | agregados e identificadores técnicos; sem nomes/valores |
| Backup | SQLite diário (API de backup) + cópia de `raw/`; Parquet é reconstruível |
| Restauração | documentada; validar SHA-256 do `raw` após restaurar |
| Auditoria | `etl_runs`, `download_history`, `change_events`, log rotativo |

---

## 16. Capacidades × limitações da fonte

| Módulo (prompt mestre §9) | Precisa de | Existe? | Estratégia |
| --- | --- | --- | --- |
| 9.1 Visão geral | registros, valores | sim | contar registros, matrículas e vínculos observados **separadamente** |
| 9.2 Ranking | nome, matrícula, UA, valor | sim | ranking por registro e por matrícula (com ressalva) |
| 9.3 Supersalários | valor, UA | sim | faixas configuráveis; composição indisponível |
| 9.4 Histórico | competência, valor | sim | série por conjunto declarado; IPCA opcional |
| 9.5 Comparação de órgãos | UA → órgão | **parcial** | depende do mapeamento; exibir cobertura; cargo indisponível |
| 9.6 Perfil individual | matrícula, histórico | **parcial** | sem cargo/situação/admissão; rotular como "matrícula" |
| 9.7 Anomalias | valor, grupo | sim | grupo por UA/mapeamento; sem cargo; critério explicável |
| 9.8 Concentração | valor por indivíduo | sim | por registro e por matrícula; declarar nível |
| 9.9 Teto constitucional | natureza das parcelas | **não** | inconclusivo por desenho; a coluna de desconto de teto não é o teto |
| 9.10 Composição | rubricas | **não** | só os 6 totais; a soma dos descontos **não** reproduz o líquido — exibir o resíduo, sem inventar rubrica |
| 9.11 Linha do tempo | admissão/desligamento | **não** | presença/ausência de registro; nunca inferir desligamento |
| 9.12 Visualizações | valores agregados | sim | ECharts; clique leva aos registros |

Filtros globais: competência, período, órgão/área (via mapeamento), faixa de valor,
tipo de folha e conjunto. **Cargo, categoria, função e situação funcional não existem** —
a UI não deve exibi-los nem simulá-los.

---

## 17. Observabilidade e monitoramento da fonte

- `etl_runs` + log rotativo respondem "o que rodou, quando, com que versão e resultado";
- `change_events` alimenta o módulo de monitoramento (mudança de arquivo, de schema, de
  volume, de totais);
- comparação de inspeções entre competências detecta mudança de schema antes do parse
  (o `inspect` já produz esse JSON);
- alertas operacionais: `integrity_ok=false`, `rows != rows_expected`, `_meta` divergente,
  build `failed`, lock órfão, competência ausente na janela esperada.

---

## 18. Desempenho e capacidade (estimativas a medir)

| Etapa | Estimativa | Observação |
| --- | --- | --- |
| Raw total | ~1,5 GB (60 competências) / ~1,8 GB (70) | medido para 60 |
| Staging | 1,2–1,8 GB | derivado, reconstruível |
| Fato Parquet | 0,4–0,8 GB | zstd 3, 70 arquivos |
| Parse (70 comp.) | 5–15 min | dominado por leitura cp1252 + transcode |
| Build (70 comp.) | 3–10 min | escrita Parquet |
| Consulta agregada (70 comp.) | 0,1–1 s | depende da agregação e do cache de páginas |
| Perfil individual (histórico completo) | < 1 s | poda por `competencia` + row group |

Números são **[hipótese]** até a Fase 3 medir com a base real.

---

## 19. Estratégia de testes por camada

| Camada | Testes |
| --- | --- |
| `ingest` | catálogo, allowlist, download retomável, SHA, detecção de mudança (já existem) |
| `etl.parse` | CSV sintético cp1252 com aspas soltas, linha ragged, valor fora do padrão, encoding errado |
| `etl.build` | duplicidade exata (grupo ≥ 2), flag de duplicidade, reconciliação, `content_fingerprint` |
| `etl.publish` | idempotência (2 execuções ⇒ 1 publicação), rollback de ponteiro, `_meta` × SQLite |
| `db.views` | schema esperado, union de runs antigos/novos, filtro por ponteiro |
| `analytics` | resultados determinísticos com dados sintéticos; conjunto vazio; grupo pequeno |
| `api` | contrato do envelope, paginação, erros, modo agregado vs detalhado |
| `web` | Playwright: navegação, filtros, estados vazios (Fase 5) |
| Integração | 2 competências reais (`202111`, `202610`) comparando com a inspeção |

Regra: teste com dados reais nunca imprime linhas; só contagens, hashes e totais.

---

## 20. Alternativas descartadas

| Alternativa | Por que foi descartada |
| --- | --- |
| Concatenar tudo em um CSV/Parquet único | rewrite total a cada mudança; rollback caro; sem poda |
| Carregar tudo em tabelas DuckDB (`.duckdb` com dados) | cópia da verdade, dois lugares para sincronizar, migração pesada |
| Usar SQLite como analítico | agregações de 18 M linhas inviáveis; contraria o prompt mestre |
| Particionar por ano | granularidade de mudança errada |
| Hive partitioning com `competencia` duplicada | conflito de coluna; complexidade sem ganho |
| Guardar caminho/versão do ETL em cada linha | infla o Parquet; redundante com manifest |
| Gerar `source_line` por `row_number()` na consulta | não determinístico com scan paralelo |
| Chave surrogate aleatória por linha | não reproduzível; impede diff entre builds |
| Deduplicar em silêncio na carga | viola integridade; esconde problema da fonte |
| Enum fechado para `TIPO_FOLHA` | domínio muda entre competências; quebra o pipeline |
| Reconstruir rubricas a partir dos totais | inventa dado |
| Criar `dim_pessoa` por nome | falso positivo; viola separação pessoa/vínculo |
| Corrigir valores monetários no ETL | corrupção silenciosa; a fonte deve ser preservada |
| Armazenar valores corrigidos pelo IPCA | duplicação e envelhecimento; série revisável |
| Byte-a-byte como critério de idempotência | Parquet não é determinístico |
| Servir o frontend com acesso direto ao DuckDB | acopla UI ao esquema; impede controle de privacidade |

---

## 21. Riscos

| Risco | Impacto | Mitigação |
| --- | --- | --- |
| Fonte muda formato sem aviso | parse falha | inspeção por lote + fail-closed + alerta |
| Fonte remove competências antigas | perda de histórico | coleta antecipada, `raw` imutável, backfill D010 |
| `TIPO_FOLHA` truncado em 20 chars | dois tipos distintos podem colidir na fonte | não decodificar; registrar limitação; nunca expandir o nome |
| `SIGLA_UA` texto livre | agrupamento por órgão é aproximação | mapeamento versionado com confiança e cobertura |
| Reuso de matrícula ao longo do tempo | histórico individual ambíguo | rótulo "matrícula", sem afirmar pessoa; investigação humana |
| Duplicidades exatas | inflam somas | flag + política explícita + impacto divulgado |
| Lock de arquivo no Windows | falha ao arquivar run antigo | builds imutáveis + retry + pendência registrada |
| Upgrade do DuckDB muda comportamento | resultados divergentes | versão fixada em `pyproject`; `LAYOUT_VERSION` |
| Memória insuficiente em agregações | query falha | `temp_directory` + `memory_limit` |
| Mapeamento de baixa cobertura | recortes por órgão enganosos | exibir cobertura; bloquear comparação abaixo do mínimo |
| `DESCONTOS EXCEDENTE DE TETO` mal interpretado | conclusão indevida sobre teto | documentar que a semântica não é oficial; módulo 9.9 inconclusivo |

---

## 22. Ordem de implementação (recorte da Fase 3)

1. `etl/canonical.py` — normalização de texto, parsing monetário estrito, hash de linha.
2. `etl/parse.py` + testes sintéticos (incluindo aspas soltas e ragged).
3. `etl/build.py` + `validate.py` (flags, duplicidade, reconciliação).
4. `db/duckdb_session.py` + `views.sql` + `_meta` snapshot.
5. `etl/publish.py` + `run.py` (reconciliação, lock, `etl_runs`/`parquet_builds`).
6. Rodar em `202111` e `202610`; comparar com a inspeção existente.
7. Só então: API analítica (Fase 4) e frontend (Fase 5).
8. Em paralelo (não bloqueante): mapeamento `SIGLA_UA`, conjuntos de folha, série IPCA.

---

## 23. Decisões propostas para o DECISION_LOG

> Numeração proposta a partir de D012 (D001–D011 já existem). O orquestrador pode renumerar.
> Formato: **ID — data — decisão — consequência**.

### D012 — 2026-11-26 — Camadas e fronteiras do pipeline analítico
Decisão: cadeia `raw imutável → staging → Parquet → views DuckDB → API → web`, com staging
derivado e reconstruível; nenhum processo fora de `etl` escreve em `parquet/` e nenhum fora
de `ingest` escreve em `raw/`.
Consequência: parsing e modelagem evoluem separadamente; reprocessar o modelo não exige
reler cp1252; toda transformação tem um único dono.

### D013 — 2026-11-26 — Layout Parquet por competência, com builds imutáveis
Decisão: `fact_pagamento/competencia=YYYYMM/run=<etl_run_id>/data.parquet`, zstd nível 3,
ordem de origem preservada, `competencia` materializada como `INTEGER`, hive partitioning
desligado.
Consequência: escrita e rollback na granularidade da fonte; `source_line` delta-comprimível;
70 arquivos por dataset, dentro da capacidade do DuckDB.

### D014 — 2026-11-26 — Publicação atômica por ponteiro `_meta`
Decisão: o estado publicado é definido por `_meta/competencia/data.parquet`; a view do fato
faz join com esse snapshot por `(competencia, etl_run_id)`.
Consequência: troca de versão é um replace de arquivo pequeno; runs em trânsito ou falhos
nunca aparecem; evita sobrescrever arquivo aberto no Windows.

### D015 — 2026-11-26 — Linhagem sem inflar o Parquet
Decisão: por linha, apenas `source_line` (INTEGER); por arquivo, `arquivo_sha256` e
`etl_run_id` como colunas constantes + metadados KV; `registro_id` derivado
(`competencia:sha8:source_line`), nunca armazenado.
Consequência: overhead desprezível (constantes colapsam no dicionário; `source_line`
sequencial) e proveniência completa sem joins obrigatórios.

### D016 — 2026-11-26 — Identidade de build e idempotência lógica
Decisão: `etl_run_id` determinístico a partir de `(competencia, sha256, etl_version,
layout_version, schema)`; idempotência verificada por `content_fingerprint`, não por
igualdade de bytes.
Consequência: reprocessar é no-op quando nada mudou; Parquet deixa de precisar ser
byte-reproduzível.

### D017 — 2026-11-26 — DuckDB apenas com views, sem cópias
Decisão: nenhuma tabela materializada no caminho analítico; views lidas de `views.sql` na
abertura da sessão; uma conexão compartilhada com lock; `temp_directory` e `memory_limit`
configuráveis.
Consequência: uma única fonte de verdade; atualização de ponteiro reflete na hora; sem
migração de dados.

### D018 — 2026-11-26 — Direção de dependências e limites de pacote
Decisão: `core ← db ← {ingest, etl, analytics} ← api`; `etl` só lê `ingest.registry`;
`analytics` não conhece caminho de arquivo; `api` não contém SQL.
Consequência: sem ciclos; troca de implementação de storage fica localizada; testes por
camada viáveis.

### D019 — 2026-11-26 — Envelope de proveniência obrigatório
Decisão: toda resposta analítica inclui indicador, competências, conjunto de folha,
mapeamento, política de duplicidade e sua base (SHA/run).
Consequência: números reproduzíveis a partir da resposta; UI e relatórios exibem metodologia
sem esforço adicional; respostas sem envelope são rejeitadas.

### D020 — 2026-11-26 — Fail-closed por competência
Decisão: violação de invariante (encoding, colunas, campos por linha, regex monetário,
contagem de linhas) falha a competência inteira, sem publicação parcial.
Consequência: mudança de formato da fonte vira incidente visível, não corrupção silenciosa.
A identidade contábil **não** é invariante: falha na maioria das linhas e é tratada como
diagnóstico (D034).

### D021 — 2026-11-26 — Reprocessamento com diff e arquivo morto
Decisão: antes de substituir um build, gerar `change_event` agregado; manter o run anterior
durante a janela de graça e depois mover para `parquet_archive/`.
Consequência: mudanças na fonte são auditáveis sem expor linhas; investigações afetadas podem
ser sinalizadas; disco controlado.

### D022 — 2026-11-26 — Compatibilidade de schema aditiva
Decisão: só colunas novas anuláveis entram sem rebuild; qualquer outra mudança de layout
incrementa `LAYOUT_VERSION` e exige rebuild total.
Consequência: `union_by_name` funciona; não existe migração parcial de Parquet.

### D023 — 2026-11-26 — Duas portas de leitura: agregada e detalhada
Decisão: endpoints agregados (k ≥ 5) alimentam dashboards e Copilot; endpoints detalhados
(nome/matrícula) exigem ação explícita e nunca são expostos à IA.
Consequência: privacidade por desenho no nível do serviço, não apenas na UI.
