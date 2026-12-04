# OPERATIONS.md — Operação local do Rio Transparência

Procedimentos de coleta, atualização, agendamento, backup e diagnóstico.
Todos os comandos rodam na raiz do repositório.

## 1. Pré-requisitos

```powershell
.\scripts\setup.ps1        # cria .venv e instala dependências
```

Os dados ficam em `data/` (fora do Git): `raw/`, `processed/`, `parquet/`,
`metadata/`, `logs/`, `backups/`, `reports/`. O caminho-base pode ser trocado com
`RIO_DATA_DIR`.

## 2. Coleta manual

```powershell
.\scripts\update_data.ps1                              # catálogo + incremental + inspeção
.\scripts\update_data.ps1 -Competencias 202111,202610  # só competências específicas
.\scripts\update_data.ps1 -SkipCatalog                 # usa catalog_latest.json local
.\scripts\update_data.ps1 -Force                       # rebaixa ignorando ETag/Last-Modified
.\scripts\update_data.ps1 -Concurrency 1               # força download sequencial
```

O script chama o CLI em `python -m riotransparencia.ingest` e retorna **código de
saída confiável** (0 = ok, 1 = falha de coleta ou de integridade), adequado ao
Agendador de Tarefas.

### Comandos diretos

```powershell
.\.venv\Scripts\python.exe -m riotransparencia.ingest catalog
.\.venv\Scripts\python.exe -m riotransparencia.ingest backfill --from 202101 --to 202110
.\.venv\Scripts\python.exe -m riotransparencia.ingest update --concurrency 4
.\.venv\Scripts\python.exe -m riotransparencia.ingest inspect --compare
```

### Backfill fora da janela publicada

A página lista 60 competências, mas o repositório ainda serve URLs diretas mais
antigas (verificado em 2026-11-26: 202101–202110 → 200; 202001 → 404).

```powershell
.\.venv\Scripts\python.exe -m riotransparencia.ingest backfill --from 202101 --to 202110
```

`backfill` só faz `HEAD` (ou `GET` de 1 byte quando o servidor não aceita HEAD):
não baixa CSV. Grava `data/metadata/catalog_extra.json` com `origin="direct-probe"`,
`verified_at`, `etag` e `content_length`, e separa `absent` (404) de
`inconclusive` (falha de rede — repita depois). `update` mescla esse arquivo ao
catálogo oficial, dando precedência ao oficial.

### Concorrência

`--concurrency N` (1..8, padrão 4) baixa cada arquivo em faixas `Range`
paralelas, conferindo `Content-Range`, tamanho total e SHA-256. Se a fonte
ignorar `Range`/`Content-Length`, cai para sequencial e registra o modo. Após 2
falhas de rede consecutivas a execução recua para 1 conexão (D038). A taxa da
fonte variou de 37 KB/s a 4 MB/s entre 25 e 26/11/2026 — meça antes de prometer
prazo.

### Série do IPCA (opcional)

```powershell
.\scripts\update_ipca.ps1   # baixa SIDRA 1737/2266 e grava data/metadata/ipca/serie.json
.\scripts\ipca_status.ps1   # período, competências e hash da série local
```

A coleta envia apenas a requisição à API oficial do IBGE; nenhum dado da folha
sai da máquina. A série local foi obtida em 2026-11-27 (240 competências,
200611–202610). O sistema funciona sem ela: com `precos=real` e série ausente,
as rotas respondem nominais com aviso `ipca_indisponivel`. A correção não é
armazenada no fato; é derivada em consulta (D061). Atualizações são manuais.

## 3. Agendamento (não configurado)

**Estado atual: a coleta é manual.** Não há tarefa agendada; o script existe e foi
testado, mas a criação da tarefa fica a critério do operador.

```powershell
.\scripts\register_schedule.ps1                      # dry-run: só mostra o comando
.\scripts\register_schedule.ps1 -Apply -Time 07:30   # cria a tarefa diária
.\scripts\register_schedule.ps1 -Remove -Apply       # remove
```

- A tarefa roda com o usuário atual, sem privilégios administrativos, janela
  oculta e limite de 6 h.
- Frequência sugerida quando for ativada: diária (a fonte publica no dia 7 e
  atualiza nos dias 12 e 20) — ou apenas nos dias 8, 13 e 21, com uma verificação
  semanal de segurança.
- Instalar a tarefa **altera o sistema** — por isso o script só age com `-Apply`.

**Melhoria pendente antes de agendar:** a etapa de inspeção do
`update_data.ps1` relê **todas** as competências a cada execução (~1,7 GB,
~2,5 min). Como os arquivos antigos já estão baixados e íntegros, o correto é
inspecionar apenas competências novas ou alteradas (o `update` já sabe quais
foram). Enquanto isso não for feito, um agendamento diário gastará CPU e I/O
sem necessidade — por isso o agendamento ficou como decisão futura.

## 4. O que observar depois de uma coleta

| Local | Conteúdo |
| --- | --- |
| `data/metadata/catalog_latest.json` | catálogo vigente (URLs, competências, nomes) |
| `data/metadata/catalog_<ts>.json` | histórico imutável de cada leitura do catálogo |
| `data/metadata/inspection_<YYYYMM>.json` | schema/qualidade por competência |
| `data/metadata/inspection_compare_<A>_vs_<B>.json` | comparação estrutural |
| `data/raw/<ano>/<mês>/` | CSV vigente |
| `data/raw/<ano>/<mês>/versions/` | versões anteriores preservadas |
| `data/operacional.sqlite3` | `files` (estado atual) e `download_history` (tentativas) |
| `data/logs/app.log` | log rotativo (2 MB × 5) |

Sinais de problema:

- `status='failed'` em `files` ou `error` preenchido em `download_history`;
- `integrity_ok=false` ou `truncate_ragged_lines_used=true` na inspeção;
- `structure.ragged=true` (linhas com número de campos diferente);
- `rows != rows_expected` na inspeção;
- aviso de SHA-256 divergente entre disco e banco.

## 5. Backup, restauração e GC

### 5.1 Backup

O SQLite opera em **WAL** (D040). O backup usa a API online do `sqlite3`
(`backup`), que gera uma cópia consistente sem parar o backend.

```powershell
# backup padrão em data/backups/backup_<timestamp>/
.\scripts\backup.ps1

# incluir também raw/ (grande; raw é imutável e normalmente não precisa)
.\scripts\backup.ps1 -IncluirRaw

# destino específico
.\scripts\backup.ps1 -Destino D:\backups\rio_20261204
```

O backup contém: SQLite consistente, `metadata/`, `parquet/_meta/`,
`reports/`, `documents/` e `manifest.json` com contagens, tamanhos e SHA-256.
Logs, `tmp/` e `raw/` (por padrão) ficam fora.

Verificação:

```powershell
.\.venv\Scripts\python.exe -m riotransparencia.ops.backup verificar data\backups\backup_20261204T120000Z
```

### 5.2 Restauração

A restauração **nunca** sobrescreve a base viva. Ela valida o manifesto/hashes
e o `PRAGMA integrity_check`, e grava em um diretório novo:

```powershell
.\scripts\restore.ps1 -Backup data\backups\backup_20261204T120000Z
# destino padrão: data/restore_<timestamp>
```

Para promover a restauração, pare o backend, confira o diretório restaurado e
mova os arquivos manualmente. Nunca edite um CSV em `data/raw/`: a integridade
é verificada por SHA-256.

### 5.3 GC de builds/staging

O GC preserva o run publicado no ponteiro e o staging do SHA vigente; remove
apenas builds/staging antigos além dos `N` mais recentes. O padrão é dry-run:

```powershell
.\scripts\gc_builds.ps1                      # dry-run
.\scripts\gc_builds.ps1 -Aplicar             # remove de verdade
.\scripts\gc_builds.ps1 -ManterBuilds 1 -ManterStaging 1 -Aplicar
```

`data/parquet/_meta/` nunca é tocado. Se o ponteiro estiver ilegível, o GC
preserva os mais recentes e registra aviso.

- Perder o banco **não** perde `raw/`: o novo `update` reconhece o arquivo em
  disco, compara o SHA-256 e arquiva a versão antiga antes de substituir (D037).

## 6. Diagnóstico rápido

```powershell
# o que está registrado no banco operacional
.\.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('data/operacional.sqlite3');print(c.execute('select competencia,status,size_bytes,collected_at from files order by competencia').fetchall())"

# tail do log
Get-Content data\logs\app.log -Tail 50

# suíte de testes
.\scripts\run_tests.ps1
```

## 7. API local de metadados

O backend sobe em `http://127.0.0.1:8000`. Rotas de leitura, apenas metadados e
agregados (nunca nome, matrícula ou valor individual):

| Rota | Conteúdo |
| --- | --- |
| `/api/health` | serviço de pé |
| `/api/status` | diretórios, banco, nº de arquivos/competências, bytes, última coleta |
| `/api/base/resumo` | competências, período, bytes em disco, registros somados, taxa de integridade |
| `/api/competencias` | por competência: status, tamanho, SHA curto, origem (`catalogo`/`backfill`), inspeção |
| `/api/competencias/{AAAAMM}` | detalhe: URL, ETag, Last-Modified, inspeção completa, histórico de tentativas |
| `/api/atualizacoes?limit=&offset=` | histórico de coletas paginado |
| `/api/qualidade` | por competência e global: `missing` por coluna, duplicidades, `integrity_checks` |
| `/api/analytics/resumo` | competência + conjunto: registros, matrículas, somas, média/mediana/percentis |
| `/api/analytics/serie` | série por competência (registros, bruto, líquido, média, mediana) |
| `/api/analytics/distribuicao` | faixas de remuneração + percentis |
| `/api/analytics/ranking` | **porta detalhada**: top N com nome/matrícula (uso local, D023) |
| `/api/analytics/concentracao` | top 1/5/10%, Gini e curva de Lorenz (sobre registros) |
| `/api/analytics/composicao` | por `TIPO_FOLHA`, com o conjunto a que pertence |
| `/api/analytics/evolucao-tipo` | série por tipo de folha (até 5 tipos) |
| `/api/analytics/supersalarios` | faixas configuráveis (20/30/40/50 mil), por tipo e recorrência |
| `/api/analytics/anomalias` | IQR ou z-score, com limites, contagens e distribuição por tipo/faixa |
| `/api/analytics/teto` | teto vigente, classificação indicativa e por tipo |
| `/api/analytics/perfil` | **porta detalhada**: trajetória de uma matrícula (vínculos, série, posição) |
| `/api/analytics/anomalias/registros` | **porta detalhada**: registros marcados como outlier |

O módulo de teto usa a tabela versionada `teto_municipal@1` (subsídio do Prefeito por vigência,
`docs/REFERENCIAS_EXTERNAS.md` §2). Em 2026 o valor é **presumido** (sem norma nova localizada) e a
resposta sinaliza isso. A classificação é **indicativa**: a fonte não informa quais parcelas
considera no teto.

Todas as rotas analíticas devolvem `envelope` de proveniência (fontes,
competências, `conjunto@versão`, `etl_run_id`, filtros, limitações) e `avisos`.
Valores monetários trafegam como **string decimal**; o float só existe na
exibição. O frontend é servido na mesma origem (`/`), sem CDN nem requisição
externa.

- SQLite é aberto em `mode=ro` + `PRAGMA query_only`; as consultas analíticas
  usam as views DuckDB do ETL (nunca cópia dos Parquet).
- Falta de arquivo/JSON corrompido não derruba a rota: o campo `avisos` explica.
- Cache em memória de 5 s para as inspeções (invalidação por `mtime`).
- Respostas **não** incluem dados pessoais; rota detalhada de registros exigirá
  decisão explícita e ação do usuário (D023/D047).

## 8. Investigações e dossiês

- As investigações ficam em `data/operacional.sqlite3` (tabelas `investigacoes`,
  `investigacao_evidencias`, `investigacao_comentarios`, `investigacao_documentos`,
  `investigacao_historico`). O backup do SQLite já cobre todo o módulo.
- Evidência é referência: competência, SHA-256 do arquivo, `source_line`, build,
  critério, resultado e valor opcional. Não copie a linha da folha para o texto da
  investigação sem necessidade.
- Quando o arquivo publicado muda, a evidência fica `alterado`/`ausente` até que o
  operador use “Revalidar”. A conclusão anterior **não** é sobrescrita.
- Dossiê: `GET /api/investigacoes/{id}/dossie?formato=html|csv|pdf|xlsx` (download local).
  PDF (`reportlab`) e Excel (`openpyxl`) estão instalados e autorizados; em ambiente sem as
  bibliotecas, a rota responde 503 explicativo e a interface desabilita o formato.
- Documentos referenciados devem ficar em `data/reports/` ou `data/documents/`;
  caminhos absolutos, `..`, `docs/` e `data/raw/` são recusados.

## 9. Monitoramento, regras e Central

- Favoritos, regras e alertas ficam em `data/operacional.sqlite3`; o backup do SQLite cobre tudo.
- Avaliação de alertas é sob demanda: `POST /api/monitoramento/alertas/avaliar` (ou botão na
  tela). Não há loop de fundo; a próxima avaliação atualiza os alertas sem duplicar por
  `(regra, competência, alvo)`.
- Regras são versionadas; alterar parâmetros incrementa a versão e registra histórico.
- Alertas e achados da Central são **sinais para revisão humana**; variação, outlier ou valor
  elevado não comprovam irregularidade. A Central não cria investigação automaticamente.
- Alertas não são apagados automaticamente quando a condição melhora: o histórico permanece e o
  operador arquiva/marca como lido explicitamente.
- A saúde da fonte usa `files`, `download_history`, `etl_competencia` e inspeções; falha de
  inspeção ausente não é o mesmo que arquivo corrompido.

## 10. Privacidade operacional

- Os CSVs contêm nomes, matrículas e valores: são dados pessoais.
- Nada de `data/` vai para o Git, para a nuvem ou para serviços externos.
- Logs e relatórios de inspeção guardam apenas agregados (contagens, taxas,
  hashes, nomes de colunas). Não registre linhas em log, issue ou chat.
- `run_backend.ps1` sobe o uvicorn com `--no-access-log`: a query string das
  rotas detalhadas (matrícula) não vai para o stdout. Se iniciar o uvicorn
  manualmente, use a mesma flag.
- As rotas detalhadas respondem com `Cache-Control: no-store`. Ainda assim, o
  histórico de rede do próprio navegador vê a requisição local; não compartilhe
  capturas de tela ou HAR com terceiros.
- A interface nunca coloca matrícula no hash da URL, em `localStorage` ou em
  `sessionStorage`; o identificador só existe no corpo da resposta local.
- Mantenha o backend em `127.0.0.1` (script padrão). Não use `--host 0.0.0.0`
  sem controle de acesso: o módulo de investigações não tem autenticação.
- Comentários, observações, conclusões e histórico de investigações também são
  conteúdo operacional sensível e não devem ser copiados para issues, chats ou
  capturas compartilhadas.
