# DECISION_LOG

Formato: **ID — data — decisão** (contexto e consequências).

## D001 — 2026-11-25 — Convenções de idioma
Interface e documentação em português; identificadores de código em inglês; commits em português.

## D002 — 2026-11-25 — Dados fora do Git
Todo dado (bruto, tratado, analítico, metadados, logs, backups) vive em `data/`, ignorado pelo Git.
Motivo: volume grande e dado pessoal não deve ser versionado nem retransmitido. Caminho
configurável via `RIO_DATA_DIR`. Padrão: `<raiz do repositório>/data`.

## D003 — 2026-11-25 — Estratégia de coleta via requests
Verificado em 2026-11-25 que a página do portal já contém, no HTML inicial, os links diretos
`https://contrachequedoc.rio.gov.br/repositorio/ArquivoTCYYYYMM.csv` (60 competências,
2021-11 a 2026-10, janela de 60 meses). O coletor usa `requests` + parsing de HTML, sem
hardcode de lista. Playwright fica como fallback apenas se a descoberta mudar. A página informa
atualizações nos dias 7/12/20 de cada mês — o monitor da fonte considerará esse ritmo.

## D004 — 2026-11-25 — Layout do código
Pacote único `src/riotransparencia` com módulos `core`, `ingest`, `etl`, `analytics`, `db`, `api`.
Frontend estático em `web/` servido pelo FastAPI. Testes em `tests/` (pytest).

## D005 — 2026-11-25 — SQLite operacional único
`data/operacional.sqlite3` concentra os dados operacionais (registro de arquivos/versões,
histórico de coleta; posteriormente investigações, regras, alertas, configurações). O
armazenamento analítico permanece em Parquet consultado por DuckDB — SQLite não é substituto
do analítico.

## D006 — 2026-11-25 — AGENTS.md desde o início
Criado no início da execução, conforme plano validado, para tornar obrigatórias a todos os
agentes as regras de privacidade, integridade, evidência de execução e escopo.

## D007 — 2026-11-26 — Coleta retomável e versionada
Download em `.part` com SHA-256 incremental, retomada por `Range`/`If-Range` e verificação contra
`Content-Length`. Conteúdo alterado na fonte move a versão vigente para
`data/raw/<ano>/<mês>/versions/` antes de substituir. Cada tentativa (inclusive as que não
baixaram nada) vira linha em `download_history`. Motivo: a fonte derruba conexões no meio do
stream, é lenta (~40 KB/s) e substitui arquivos antigos sem changelog
(`Last-Modified` de 202111 = 2026-11-20).

## D008 — 2026-11-26 — Inspeção com quoting desabilitado + verificação de integridade
Os CSVs da fonte contêm 2 aspas duplas soltas por arquivo. Com o quoting padrão do Polars, a
aspa abre uma região citada e ~91 mil linhas são absorvidas (`ComputeError: CSV malformed`).
Decisão: ler com `quote_char=None`, varrer o arquivo em bytes antes do parse (linhas físicas,
distribuição de campos/linha, aspas) e comparar `rows` com `rows_expected`. `truncate_ragged_lines`
passa a ser último recurso registrado, nunca comportamento silencioso (`integrity_ok`).
Consequência: `inspect` v1.1.0 reprova (`integrity_ok=false`) em vez de truncar.

## D009 — 2026-11-26 — Logs do CLI em stdout
No Windows PowerShell 5.1, comando nativo que escreve em stderr gera `NativeCommandError` e faz a
sessão terminar com código 1 mesmo quando o processo retorna 0. O `setup_logging` passou a enviar
o console para stdout (`use_stderr` disponível), preservando o arquivo rotativo. Consequência:
código de saída do CLI é confiável para o Agendador de Tarefas.

## D010 — 2026-11-26 — Escopo da coleta: 70 competências (5 anos)
Decisão do usuário: coletar 202101–202610, além das 60 do catálogo publicado. Evidência
(2026-11-26): URLs diretas de 202101–202110 respondem 200; 202001 responde 404 — ou seja, existe
retenção maior que a janela listada, mas não infinita. As 10 competências extras serão registradas
com origem "fora da janela publicada" e coletadas em ordem cronológica crescente. O download
completo usa concorrência limitada, calibrada por medição (1 vs 2 vs 4 conexões), com recuo para 1
conexão se a fonte responder com 503/reset em série.

## D011 — 2026-11-26 — Scripts PowerShell em ASCII puro
O Windows PowerShell 5.1 lê `.ps1` como ANSI e interpreta aspas curvas (produzidas por editores em
UTF-8) como delimitador de string, quebrando o script. Todos os `.ps1` do projeto usam apenas
ASCII. Mensagens acentuadas ficam na documentação e na saída do Python (UTF-8), não nos scripts.
