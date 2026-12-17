# CHANGELOG

Formato inspirado em Keep a Changelog. Datas em ISO (UTC). O projeto ainda não
tem release público; as entradas registram marcos internos verificáveis.

## [0.1.0] — 2026-12-17

### Fase 11 — Navegação, rankings paginados e recortes detalhados

Adicionado
- Portas detalhadas paginadas: `GET /api/analytics/ranking` (`offset`/`total`,
  tamanho de página 25–500 e ordenação completa), `GET
  /api/analytics/concentracao/registros` (top 1%/5%/10%, limiar p99/p95/p90,
  empates incluídos), `POST /api/analytics/supersalarios/registros` (piso,
  área, tipo de folha, busca local no corpo JSON) e ampliação de
  `/api/analytics/anomalias/registros` (offset/ordem).
- `GET /api/analytics/concentracao` aceita `area` opcional (mapeamento_ua@1);
  Concentração passa a integrar os filtros globais de área.
- Busca livre local em Supersalários por nome, matrícula ou unidade, sem
  query string, sem eco em metadados e sem persistência no navegador.
- Perfil individual exibe `nome` observado mais recente e `nomes_observados`;
  clique em linhas detalhadas abre o perfil via handoff em memória (sem URL,
  storage ou logs).
- Sidebar recolhível em trilho, barra de filtros globais recolhível, grupos
  expansíveis (Análise/Indivíduo abertos por padrão), destaque de títulos com
  linha + acento lateral + contador, hubs com abas internas e rota inicial
  Rankings. Preferências visuais em `localStorage` (`rio:ui:v1`) sem dados
  pessoais.
- Tabelas sem altura fixa em `vh`; roving tabindex nas linhas; paginação
  compartilhada (`components/registros.js`).

Corrigido
- Links das views que usavam `data-nav` sem valor (atalhos da Visão Geral,
  Concentração → Distribuição etc.) voltam a navegar corretamente.
- Remoção do scroll interno fixo que causava sensação de travamento nas
  tabelas Tabulator.

Testes
- Novos testes de API para paginação/ordenação, concentração por área,
  supersalários detalhados e busca sem eco; testes estáticos de links/alturas
  e E2E Playwright para rota inicial, recolhimento, hubs, perfil e detalhes.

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
