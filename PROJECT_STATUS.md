# PROJECT_STATUS

Atualizado em: 2026-11-25

## Fase atual

**Fase 1 — Diagnóstico e base do projeto** (em andamento) · Fase 2 — Coleta e armazenamento (iniciada via subagente)

## Concluído

- [x] Plano validado com o usuário; inspeção inicial do repositório e do portal oficial.
- [x] Portal verificado (2026-11-25): página pública sem autenticação; 60 links CSV
      (competências 2021-11 a 2026-10) com padrão `https://contrachequedoc.rio.gov.br/repositorio/ArquivoTCYYYYMM.csv`;
      página informa disponibilidade a partir do dia 7 e atualizações nos dias 12 e 20.
- [x] Estrutura base do repositório: `src/riotransparencia`, `tests`, `scripts`, `docs`; `AGENTS.md`; `.gitignore`; `pyproject.toml`.
- [x] Configuração central (`core/config.py`, prefixo `RIO_`) e logging rotativo (`core/logging.py`).
- [x] API mínima FastAPI (`/api/health`, `/api/status`) e bootstrap do SQLite operacional.
- [x] Ambiente virtual criado (Python 3.14.4) e dependências instaladas com imports validados.
- [x] Testes iniciais executados (API, config, idempotência do bootstrap) — ver relatório da Fase 1.

## Em andamento

- [ ] `data-engineer`: camada de ingestão (catálogo, downloader incremental com SHA-256 e registro em SQLite) + diagnóstico dos schemas reais dos CSVs (2 competências representativas) + `docs/DATA_SOURCES.md`.

## Pendências (próximas fases)

- Fase 2: download completo versionado após medição de tamanho; atualização incremental e agendada.
- Fase 3: ETL, modelagem analítica (Parquet/DuckDB), validações, idempotência, rastreabilidade.
- Fase 4: API analítica e serviços. Fase 5: frontend (ECharts, filtros globais).
- Fase 6–9: módulos analíticos, monitoramento/investigações, qualidade, Rio Copilot (opcional, local).
- `docs/ARCHITECTURE.md` será produzido pelo `architect` junto do desenho do ETL (Fase 3).

## Problemas abertos

- Nenhum registrado. Compatibilidade do Python 3.14 com as dependências confirmada na instalação (ver Fase 1).

## Decisões recentes

- Ver `docs/DECISION_LOG.md` (D001–D006).
