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
- [ ] Validação manual final da Fase 8 em navegador real.

## Próximo

### Fase 9 — Rio Copilot
- [x] Configuração local OpenAI-compatible (Ollama/LM Studio).
- [x] Ferramentas controladas e somente leitura (11 ferramentas agregadas).
- [x] Modo agregado, sem dados pessoais no contexto.
- [x] UI de configuração e chat (`#/copilot`).
- [x] Testes com servidor mock.
- [ ] Validação real com modelo local (depende de Ollama/LM Studio ativo).

### Fase 10 — Finalização
- [ ] Exportações gerais CSV/Excel/PDF com metodologia e limitações.
- [ ] Relatórios gerais.
- [ ] Backups automatizados e restauração validada.
- [ ] Suíte Playwright/E2E.
- [ ] Agendamento documentado/pronto para configuração (sem ativar sem
      autorização, D054).
- [ ] GC de builds/staging.
- [ ] Refatoração controlada de `api/services/analytics.py`.
- [ ] Checklist final de `instrucoes_projeto.md` §24.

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
