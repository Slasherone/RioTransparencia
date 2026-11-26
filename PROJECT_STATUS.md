# PROJECT_STATUS

Atualizado em: 2026-11-26

## Fase atual

**Fases 1–4 concluídas** (diagnóstico, coleta, ETL/modelagem e API).
**Fase 5 — frontend: primeira entrega concluída** (9 telas, offline).
**Próximo:** módulos analíticos avançados (Fase 6) e operação agendada.

## Concluído

### Fase 1 — Diagnóstico e base do projeto
- [x] Plano validado; inspeção do repositório e do portal oficial.
- [x] Estrutura base, `AGENTS.md`, configuração `RIO_*`, logging, API mínima, bootstrap do SQLite.
- [x] Ambiente virtual (Python 3.14.4) com dependências validadas.

### Fase 2 — Coleta e armazenamento
- [x] Catálogo (parse tolerante, allowlist, retry), registry com WAL, downloader com retomada/versionamento.
- [x] Download concorrente por faixas `Range` (`--concurrency` 4), `Content-Range` e SHA-256 conferidos,
      fallback sequencial, recuo para 1 conexão (D038).
- [x] Backfill das 10 competências fora da janela publicada, em arquivo separado (D039).
- [x] **70 competências (202101–202610), 1.791.361.900 bytes, em 12,5 min, zero falhas.**
- [x] Inspeção das 70: **`integrity_ok=true` em 70/70**, 17.304.627 registros, 0 reprovadas.
- [x] Scripts de coleta e agendamento (dry-run), `docs/OPERATIONS.md`, `docs/DATA_SOURCES.md` completo.

### Fase 3 — ETL e modelagem
- [x] Pacote `etl/` (parse, build, validate, publish, store, views, run, CLI `build`/`status`).
- [x] Staging tipado: `MATRICULA` texto (D044), `Decimal(14,2)`, `source_line` + SHA na identidade,
      aspas literais e matrícula malformada marcadas, linhas em branco fora da leitura.
- [x] Validação fail-closed por competência (10 colunas, linhas, SHA, formato monetário) e
      diagnósticos não bloqueantes (desvio contábil, duplicidade, multiplicidade de chave).
- [x] Parquet `fact_pagamento/competencia=YYYYMM/run=<id>/data.parquet` (zstd), builds imutáveis,
      publicação atômica por `_meta` com rollback, `etl_runs`/`etl_competencia` no SQLite.
- [x] Conjuntos versionados: `folha_mensal@1` = `NORMAL` (aprovado, D046); `complementos@1` = não-NORMAL
      (proposto, D049).
- [x] **Build completo: 70/70 publicados em 82,7 s; segunda rodada `unchanged` em 2,4 s.**
- [x] Views DuckDB: `v_pagamento`, `v_chave_registro`, `v_desvio_liquido`, `v_folha_conjunto` (D051).
- [x] Parquet 507,4 MB; staging 827,0 MB; derivado total ~1,24 GiB.
- [x] Números do ETL conferem com a inspeção em **70/70** competências (linhas, duplicidades).

### Fase 4 — API
- [x] Metadados: `/api/health`, `/api/status`, `/api/competencias`, `/api/competencias/{AAAAMM}`,
      `/api/atualizacoes`, `/api/base/resumo`, `/api/qualidade`.
- [x] Analítica (DuckDB): `/api/analytics/resumo`, `serie`, `distribuicao`, `ranking` (porta detalhada, D023),
      `concentracao` (percentual populacional, D052), `composicao`, `evolucao-tipo`.
- [x] Envelope de proveniência em todas as rotas analíticas; valores monetários como string decimal.
- [x] SQLite read-only, cache de 30 s, erros em problem details, `avisos` em vez de 500 (D047).
- [x] Medido nos 70 arquivos: rotas analíticas em 99–517 ms; agregadas sem nome/matrícula (teste explícito).

### Fase 5 — Frontend (primeira entrega)
- [x] Design system dark responsivo, navegação por hash, filtros globais (competência + conjunto)
      persistidos em `sessionStorage` e na URL.
- [x] Telas: Visão geral, Competências (Tabulator + drawer), Atualizações, Qualidade, Remunerações,
      Rankings (cartões no celular), Distribuição, Concentração, Composição e Metodologia.
- [x] ECharts 5.6.1 e Tabulator 6.7.1 vendorizados; **zero requisições externas**; `robots.txt` + `noindex`.
- [x] Estados de carregamento/vazio/erro, acessibilidade (foco, teclado, ARIA, contraste), avisos de
      leitura responsável e envelope de proveniência por painel.
- [x] Testes de guarda: nenhum recurso externo, vendor presente, API serve `/` sem sombrear `/api/*`.

## Em andamento

- Nada em execução. Próximo bloco: Fase 6 (módulos analíticos) e operação agendada.

## Fatos medidos (evidência em `docs/DATA_SOURCES.md` §5–6)

- 10 colunas idênticas em 69/70; `202405` difere só no tipo inferido de `MATRICULA` (1 valor malformado).
- `MATRICULA` é texto: 19–28% com zero à esquerda; como inteiro funde 714/528 identificadores (D044).
- Chave `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` não única: 191.786 chaves com mais de um registro na base.
- Duplicidade exata: 104.036 grupos / 123.791 linhas extras, em 53 de 70 competências; nada removido.
- `bruto − descontos = líquido` não fecha (6.892.981 zeros, 10.411.646 negativos, 0 positivos) — diagnóstico.
- `REMUNERAÇÃO LÍQUIDA` negativa em 10.349 linhas (0,0598%), todas as competências; nenhuma outra coluna (D048).
- `TIPO_FOLHA` truncado em 20 caracteres; 15–31 valores por competência; sem dicionário oficial (D041).

## Pendências

- Fase 5 (2ª entrega): telas de perfil individual, série por órgão, exportações, editor de faixas.
- Fase 6–9: supersalários, anomalias, teto constitucional, perfil individual, monitoramento,
  investigações/evidências/dossiês, Rio Copilot local.
- Fase 3 (dívidas): `mapeamento_ua` v001; `v_unidade`/`v_vinculo_competencia`/`v_matricula_competencia`;
  retenção/GC de staging e de builds antigos; bump de `ETL_VERSION` se a rastreabilidade exigir.
- Operação: **agendamento não configurado por decisão do usuário** (2026-11-26). Quando
  desejado: otimizar a inspeção para rodar só em competências novas/alteradas e então
  `register_schedule.ps1 -Apply` (ver `docs/OPERATIONS.md` §3).
- Suíte de UI (Playwright) para navegação, filtros, tabelas, drawer, estados e responsividade.
- Conteúdo: pedido LAI (dicionário, domínio de `TIPO_FOLHA`, formato de `SIGLA_UA`).

## Problemas abertos

- Sem dicionário oficial: `TIPO_FOLHA`/`SIGLA_UA` dependem de conjuntos e mapeamentos versionados (D041).
- Natureza dos excedentes de chave não determinável pela fonte: preservados e marcados.
- `complementos@1` aguarda validação do usuário para deixar de ser `proposto`.

## Testes e qualidade

- `pytest tests`: **184 passando**; `ruff check src tests` limpo.
- Cobertura: ingestão (catálogo, downloader, inspeção, registry), ETL (T01–T28), API (metadados 20 +
  analítica 38), base/health e guardas do frontend (offline e montagem estática).

## Decisões recentes

- `docs/DECISION_LOG.md`: D001–D052.
