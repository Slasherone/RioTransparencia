# PROJECT_STATUS

Atualizado em: 2026-11-26

## Fase atual

**Fases 1–3 concluídas** (diagnóstico, coleta e ETL/modelagem).
**Fase 4 — API analítica: parcial** (metadados prontos; consultas analíticas a construir).
**Fase 5 — frontend: não iniciada.**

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

### Fase 4 — API (parcial)
- [x] `/api/health`, `/api/status` (enriquecido), `/api/competencias`, `/api/competencias/{AAAAMM}`,
      `/api/atualizacoes`, `/api/base/resumo`, `/api/qualidade`.
- [x] SQLite read-only, sem dados pessoais nas respostas, cache de 5 s, `avisos` em vez de 500 (D047).
- [ ] Consultas analíticas (rankings, séries, concentração, teto, composição) sobre as views do ETL.

## Em andamento

- Nada em execução. Próximo bloco: endpoints analíticos (Fase 4) e frontend (Fase 5).

## Fatos medidos (evidência em `docs/DATA_SOURCES.md` §5–6)

- 10 colunas idênticas em 69/70; `202405` difere só no tipo inferido de `MATRICULA` (1 valor malformado).
- `MATRICULA` é texto: 19–28% com zero à esquerda; como inteiro funde 714/528 identificadores (D044).
- Chave `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` não única: 191.786 chaves com mais de um registro na base.
- Duplicidade exata: 104.036 grupos / 123.791 linhas extras, em 53 de 70 competências; nada removido.
- `bruto − descontos = líquido` não fecha (6.892.981 zeros, 10.411.646 negativos, 0 positivos) — diagnóstico.
- `REMUNERAÇÃO LÍQUIDA` negativa em 10.349 linhas (0,0598%), todas as competências; nenhuma outra coluna (D048).
- `TIPO_FOLHA` truncado em 20 caracteres; 15–31 valores por competência; sem dicionário oficial (D041).

## Pendências

- Fase 4: consultas analíticas e envelope de proveniência na API.
- Fase 5: frontend (ECharts, filtros globais, dark mode, responsividade).
- Fase 6–9: módulos analíticos, monitoramento/investigações, qualidade documentada, Rio Copilot local.
- Fase 3 (dívidas): `mapeamento_ua` v001; `v_unidade`/`v_vinculo_competencia`/`v_matricula_competencia`;
  retenção/GC de staging e de builds antigos; bump de `ETL_VERSION` se a rastreabilidade exigir.
- Operação: agendar coleta diária (`register_schedule.ps1 -Apply`) e ETL incremental diário.
- Operação: inspeção diária reprocessa 70 arquivos; avaliar inspeção só de novos/alterados.
- Conteúdo: pedido LAI (dicionário, domínio de `TIPO_FOLHA`, formato de `SIGLA_UA`).

## Problemas abertos

- Sem dicionário oficial: `TIPO_FOLHA`/`SIGLA_UA` dependem de conjuntos e mapeamentos versionados (D041).
- Natureza dos excedentes de chave não determinável pela fonte: preservados e marcados.
- `complementos@1` aguarda validação do usuário para deixar de ser `proposto`.

## Testes e qualidade

- `pytest tests`: **143 passando**; `ruff check src tests` limpo.
- Cobertura: ingestão (catálogo, downloader, inspeção, registry), ETL (T01–T28), API (20), base/health.

## Decisões recentes

- `docs/DECISION_LOG.md`: D001–D051.
