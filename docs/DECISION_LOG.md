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
