# PROJECT_STATUS

Atualizado em: 2026-11-26

## Fase atual

**Fase 2 — Coleta e armazenamento** (fechada a base; em andamento a coleta completa)
· Fase 3 — ETL e modelagem (próxima)

## Concluído

### Fase 1 — Diagnóstico e base do projeto
- [x] Plano validado; inspeção inicial do repositório e do portal oficial.
- [x] Portal verificado: página pública sem autenticação; links CSV com padrão
      `ArquivoTCYYYYMM.csv`; catálogo com 60 competências (202111–202610); atualizações nos dias 7/12/20.
- [x] Estrutura base: `src/riotransparencia`, `tests`, `scripts`, `docs`; `AGENTS.md`; `.gitignore`; `pyproject.toml`.
- [x] Configuração central (`core/config.py`, prefixo `RIO_`) e logging rotativo (`core/logging.py`).
- [x] API mínima FastAPI (`/api/health`, `/api/status`) e bootstrap do SQLite operacional.
- [x] Ambiente virtual (Python 3.14.4) com dependências instaladas e imports validados.

### Fase 2 — Coleta e armazenamento
- [x] `ingest/catalog.py` — parse tolerante do HTML, validação AAAAMM, allowlist de domínios,
      retry, catálogo datado + `catalog_latest.json`. Executado real: 60 arquivos, sem lacunas.
- [x] `ingest/registry.py` — tabelas `files` e `download_history` (DDL idempotente).
- [x] `ingest/downloader.py` — HEAD + GET condicional (304 verificado), stream `.part` com SHA-256,
      retomada `Range`/`If-Range`, versionamento em `versions/`, guarda de 1 GiB, retry/backoff.
- [x] `ingest/inspect_csv.py` — encoding, delimitador, EOL, transcode, schema estrito e textual,
      nulos/vazios, padrões, duplicidades, colunas de competência, comparação entre inspeções.
- [x] **Correção de integridade (D008)**: `quote_char=None` (aspas soltas na fonte) + varredura
      estrutural em bytes + `integrity_ok`; `truncate_ragged_lines` só como último recurso registrado.
- [x] Prints de tamanho dos 60 arquivos medidos por HEAD (1.474 MiB no total) e documentados.
- [x] Inspeção real executada em 202111 e 202610: 231.789 e 282.099 registros, `integrity_ok=true`,
      schema idêntico (10 colunas), 0 ausentes, duplicidades exatas 60/30 e 850/425.
- [x] `docs/DATA_SOURCES.md` completo (7 placeholders preenchidos, incluindo grão e limitações).
- [x] Idempotência verificada em execução real: segundo `update` → `unchanged`, sem download.
- [x] `scripts/update_data.ps1` e `scripts/register_schedule.ps1` (dry-run por padrão) + `docs/OPERATIONS.md`.
- [x] Logs do CLI em stdout (D009) — código de saída confiável no PowerShell 5.1.
- [x] Suíte de testes: **49 passando** (`pytest tests -q`), incluindo regressão de aspas soltas e
      de linhas malformadas.

## Em andamento

- [ ] `data-engineer`: concorrência limitada no download (medir 1 vs 2 vs 4 conexões e/ou chunks
      `Range`; recuar para 1 se houver 503/reset em série) + coleta das 70 competências
      (202101–202610, ordem cronológica crescente, `--attempts 12`, em background).

## Pendências (próximas fases)

- Fase 2: backfill das 10 competências fora da janela publicada, com origem registrada (D010).
- Fase 3: ETL, modelagem analítica (Parquet/DuckDB), validações, idempotência, rastreabilidade.
- Fase 4: API analítica e serviços. Fase 5: frontend (ECharts, filtros globais).
- Fase 6–9: módulos analíticos, monitoramento/investigações, qualidade, Rio Copilot (opcional, local).
- `docs/ARCHITECTURE.md` e `docs/DATA_MODEL.md` a produzir pelo `architect` com o desenho do ETL.
- Mapeamento documentado `SIGLA_UA` → órgão/área (não existe dimensão oficial na fonte).

## Problemas abertos

- Nenhum bloqueador. Riscos conhecidos (velocidade/instabilidade da fonte, quoting, `TIPO_FOLHA`
  truncado, ausência de cargo/categoria) estão registrados em `docs/DATA_SOURCES.md` §9.

## Decisões recentes

- Ver `docs/DECISION_LOG.md` (D001–D011). Destaques: D007 (retomada/versionamento), D008 (quoting
  e integridade), D010 (70 competências), D011 (scripts em ASCII).
