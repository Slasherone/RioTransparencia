# CHANGELOG

Formato inspirado em Keep a Changelog. Datas em ISO (UTC). O projeto ainda não
tem release público; as entradas registram marcos internos verificáveis.

## [0.1.0] — 2026-12-04

### Fase 10 — Finalização

Adicionado
- Exportações gerais agregadas em CSV/XLSX/PDF (`POST /api/exportacoes`,
  `GET /api/exportacoes/indicadores`) e tela `#/exportacoes`.
- Backup/restauração (`riotransparencia.ops.backup`, `scripts/backup.ps1`,
  `scripts/restore.ps1`) com manifesto, hashes e `integrity_check`.
- GC de builds/staging (`riotransparencia.ops.gc`, `scripts/gc_builds.ps1`),
  preservando publicação e SHA vigente.
- Suíte E2E com Playwright (`tests/e2e/`) cobrindo navegação, telas novas e
  exportação CSV.
- Testes de exportação, backup/restauração e GC.

Alterado
- `api/services/analytics.py` foi dividido em mixins por domínio
  (`analytics_base`, `analytics_agregados`, `analytics_orgaos`,
  `analytics_risco`, `analytics_individuo`) e `analytics_common.py`; a API
  pública `AnalyticsService` e as constantes reexportadas permanecem estáveis.

### Fase 9 — Rio Copilot local

Adicionado
- Pacote `src/riotransparencia/copilot/` com configuração local, cliente
  OpenAI-compatible, catálogo de ferramentas e serviço de laço de ferramentas.
- Rotas `GET /api/copilot/status`, `GET/PUT /api/copilot/config`,
  `GET /api/copilot/ferramentas` e `POST /api/copilot/chat`.
- Tela `#/copilot` com configuração, chat e chips das ferramentas usadas.
- Testes em `tests/test_copilot.py` (10 testes) com cliente mock; nenhuma
  chamada externa.
- Guardrails: endpoint local por padrão, desligado por padrão, somente
  agregados, sem SQL/escrita, histórico limitado, chave nunca devolvida.

### Fase 8 — Qualidade, dicionário, linhagem e documentação

Adicionado
- Registro versionado de indicadores (`analytics/indicators.py`,
  `GET /api/indicadores`, `GET /api/indicadores/{id}` e tela `#/indicadores`).
- Indicadores completos de qualidade em `GET /api/qualidade`: integridade,
  completude, unicidade, consistência contábil, atualidade, estabilidade de
  schema e cobertura histórica, além da visão por coluna.
- Auditoria do ETL (`GET /api/etl/auditoria`,
  `GET /api/etl/auditoria/{run_id}` e tela `#/etl`), com conferência entre o
  ponteiro publicado e `etl_competencia`.
- Dicionário de dados versionado (`GET /api/dicionario` e `#/dicionario`).
- Linhagem navegável por competência (`GET /api/linhagem` e `#/linhagem`).
- Documentos `METHODOLOGY.md`, `DATA_DICTIONARY.md`, `ETL.md`, `SECURITY.md`,
  `TESTING.md`, `USER_GUIDE.md`, `ROADMAP.md` e este `CHANGELOG.md`.
- Testes da Fase 8 em `tests/test_qualidade_fase8.py` (8 testes).

Alterado
- `GET /api/qualidade` passou a devolver `indicadores` e `colunas` sem remover
  os campos anteriores.
- Navegação do frontend ganhou “Auditoria ETL” (Panorama) e “Indicadores”,
  “Dicionário de dados” e “Linhagem” (Referência).

Não alterado
- Nenhum CSV bruto, Parquet ou valor oficial. Nenhum dado pessoal passou a ser
  exposto em rotas agregadas.

## [0.1.0] — 2026-11-26

### Fase 7 — Monitoramento e investigações
- Investigações persistentes, evidências referenciadas, revalidação, impacto e
  dossiê HTML/CSV/PDF/XLSX.
- Monitoramento da fonte e institucional, favoritos, regras versionadas,
  alertas e Central de Inteligência.

### Fase 6 — Inteligência analítica
- Rankings, supersalários, anomalias, teto, perfil, órgãos/áreas,
  concentração, composição, comparação, timeline e IPCA.

### Fases 1–5 — Base, coleta, ETL, API e frontend
- Estrutura, coleta de 70 competências, ETL com Parquet/DuckDB, API de
  metadados/analítica e frontend offline.
