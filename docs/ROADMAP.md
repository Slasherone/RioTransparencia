# ROADMAP.md — Roadmap do Rio Transparência

> Atualizado em 2026-12-04. O roadmap é vivo: mudanças de escopo ou de
> prioridade devem ser registradas em `docs/DECISION_LOG.md`.

## Concluído

### Fases 1–2 — Base e coleta
- Estrutura do projeto, configuração `RIO_*`, logging, SQLite operacional.
- Catálogo, download retomável com `Range`, SHA-256, versionamento e backfill.
- 70 competências `202101–202610`; inspeção 70/70 íntegra.

### Fase 3 — ETL e modelagem
- Staging tipado, validação fail-closed, Parquet com builds imutáveis,
  publicação atômica, views DuckDB, idempotência.
- Conjuntos `folha_mensal@1` e `complementos@1` (proposto).

### Fase 4 — API
- Metadados, analytics, envelope de proveniência, portas agregada/detalhada,
  SQLite read-only, cache e problem details.

### Fase 5 — Frontend
- Design system dark, 19 telas, ECharts/Tabulator vendorizados, offline,
  acessibilidade, estados de erro/vazio/carregando.

### Fase 6 — Inteligência analítica
- Rankings, supersalários, anomalias, teto, perfil, órgãos/áreas,
  concentração, composição, comparação, timeline e IPCA nominal/real.

### Fase 7 — Monitoramento e investigações
- Investigações persistentes, evidências, revalidação, dossiês.
- Fonte/institucional, favoritos, regras versionadas, alertas e Central.

## Em andamento

### Fase 8 — Qualidade e documentação
- [x] Registro versionado de indicadores (`/api/indicadores`).
- [x] Indicadores completos de qualidade (`/api/qualidade`).
- [x] Auditoria do ETL na UI (`/api/etl/auditoria`, `#/etl`).
- [x] Dicionário interativo (`/api/dicionario`, `#/dicionario`).
- [x] Linhagem navegável (`/api/linhagem`, `#/linhagem`).
- [x] Interface de indicadores (`#/indicadores`).
- [x] Documentos `METHODOLOGY`, `DATA_DICTIONARY`, `ETL`, `SECURITY`,
      `TESTING`, `USER_GUIDE`, `ROADMAP`, `CHANGELOG`.
- [x] Validação em navegador real (E2E Playwright com base sintética).

## Próximo

### Fase 9 — Rio Copilot
- [x] Configuração local OpenAI-compatible (Ollama/LM Studio).
- [x] Ferramentas controladas e somente leitura (11 ferramentas agregadas).
- [x] Modo agregado, sem dados pessoais no contexto.
- [x] UI de configuração e chat (`#/copilot`).
- [x] Testes com servidor mock.
- [ ] Validação real com modelo local (depende de Ollama/LM Studio ativo).

### Fase 10 — Finalização
- [x] Exportações gerais CSV/Excel/PDF com metodologia e limitações
      (`POST /api/exportacoes`, `#/exportacoes`).
- [x] Relatórios gerais agregados com metadados, fórmula e limitações.
- [x] Backups e restauração validados (`scripts/backup.ps1`,
      `scripts/restore.ps1`, `riotransparencia.ops.backup`).
- [x] Suíte Playwright/E2E (`tests/e2e/`).
- [x] Agendamento documentado/pronto para configuração (sem ativar sem
      autorização, D054).
- [x] GC de builds/staging (`scripts/gc_builds.ps1`,
      `riotransparencia.ops.gc`).
- [x] Refatoração controlada do serviço analítico em mixins por domínio.
- [x] Checklist final de `instrucoes_projeto.md` §24 (ver `PROJECT_STATUS.md`).

### Fase 11 — Navegação e recortes detalhados (em validação manual)
- [x] Sidebar/filtros recolhíveis, grupos expansíveis, hubs com abas e rota inicial Rankings.
- [x] Links `data-nav` corrigidos e tabelas sem altura fixa em `vh`.
- [x] Ranking paginado/ordenável e clique → Perfil (handoff em memória).
- [x] Concentração com área e detalhe top 1%/5%/10%; Supersalários detalhado com busca
      via POST; Anomalias detalhadas paginadas.
- [x] Perfil com nome observado mais recente.
- [x] Documentação, testes de API/estáticos/E2E e `ruff` verdes (ver `PROJECT_STATUS.md`).

## Backlog / dependências externas

- Dicionário oficial de `TIPO_FOLHA`/`SIGLA_UA` e árvore de UAs (pedido LAI).
- Promoção de `complementos@1` de `proposto` para `aprovado` (validação do
  usuário).
- Natureza das parcelas do teto (inconclusiva por desenho da fonte).
- Composição por rubrica (indisponível na fonte).
- Histórico de versões do IPCA (revisões do IBGE).
- Associação de possíveis vínculos por nome, com confiança (Fase 6 restos).

## Critério de conclusão do projeto

O projeto só é considerado concluído quando os 15 critérios de
`instrucoes_projeto.md` §24 estiverem atendidos e comprovados por execução
real, documentação atualizada e testes verdes.
