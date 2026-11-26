# PROJECT_STATUS

Atualizado em: 2026-11-26

## Fase atual

**Fase 2 — Coleta e armazenamento: concluída.**
**Fase 3 — ETL e modelagem: próxima** (arquitetura e modelo já definidos).

## Concluído

### Fase 1 — Diagnóstico e base do projeto
- [x] Plano validado; inspeção do repositório e do portal oficial.
- [x] Estrutura base (`src/riotransparencia`, `tests`, `scripts`, `docs`), `AGENTS.md`, `.gitignore`, `pyproject.toml`.
- [x] Configuração central (`RIO_*`) e logging rotativo; API mínima (`/api/health`, `/api/status`); bootstrap do SQLite.
- [x] Ambiente virtual (Python 3.14.4) com dependências validadas.

### Fase 2 — Coleta e armazenamento
- [x] `ingest/catalog.py` — parse tolerante do HTML, allowlist de domínios, retry, catálogo datado + `catalog_latest.json`.
- [x] `ingest/registry.py` — `files` e `download_history` (com `attempts`/`bytes_partial`), WAL + `busy_timeout`, upsert atômico.
- [x] `ingest/downloader.py` — HEAD + GET condicional (304), `.part` com SHA-256, retomada `Range`/`If-Range`,
      versionamento em `versions/`, guarda de 1 GiB, validação de payload, allowlist em redirects.
- [x] Download concorrente por faixas (`--concurrency`, padrão 4): `Content-Range` validado, SHA-256 conferido,
      fallback sequencial, recuo para 1 conexão após 2 falhas (D038).
- [x] `backfill --from/--to` (só HEAD) → `catalog_extra.json` separado do catálogo oficial (D039).
- [x] `ingest/inspect_csv.py` v1.2.0 — quoting desabilitado, varredura estrutural em bytes, `integrity_checks`,
      transcode estrito com fallback `latin-1`, remoção de linhas em branco na cópia de leitura, sem extremos de
      identificador/dinheiro nos metadados (D036, D037, D045).
- [x] **Coleta completa: 70 competências (202101–202610), 1.791.361.900 bytes, em 12,5 min, zero falhas.**
- [x] **Inspeção completa: 70/70 com `integrity_ok=true`, 17.304.627 registros, 0 reprovadas.**
- [x] `docs/DATA_SOURCES.md` completo (fonte, catálogo, formato, schema por competência, grão, riscos).
- [x] `scripts/update_data.ps1` e `scripts/register_schedule.ps1` (dry-run por padrão) + `docs/OPERATIONS.md`.
- [x] Suíte de testes: **95 passando**; `ruff check src tests` limpo.

### Fatos medidos sobre os dados (evidência em `docs/DATA_SOURCES.md` §5–6)
- [x] 10 colunas idênticas em 69 das 70 competências; `202405` difere apenas no tipo inferido de `MATRICULA`
      (1 registro malformado em 213.892).
- [x] `MATRICULA` é texto: 19–28% dos valores têm zero à esquerda; ler como inteiro funde identificadores
      (714 e 528 colisões medidas). Decisão D044.
- [x] A chave `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` **não é única**: 1.013 e 1.574 linhas excedentes.
- [x] A identidade `bruto − descontos = líquido` **não fecha** (68,25% e 32,77% dos casos; nunca positiva),
      e fecha 100% nas linhas sem desconto. Valores oficiais independentes (D034).
- [x] 810 linhas em branco em 9 competências; 2 competências com bytes indefinidos em cp1252 (D045).
- [x] `TIPO_FOLHA` truncado em 20 caracteres na origem; 15–31 valores por competência; sem dicionário oficial
      (`docs/REFERENCIAS_EXTERNAS.md`).

### Arquitetura e documentação
- [x] `docs/ARCHITECTURE.md` e `docs/DATA_MODEL.md` (camadas, Parquet/DuckDB, linhagem, conjuntos de folha,
      duplicidades preservadas, sem entidade "pessoa"). Decisões D012–D035.
- [x] `docs/REFERENCIAS_EXTERNAS.md` — ausência de dicionário oficial, teto por vigência (subsídio do Prefeito),
      IPCA (SIDRA 1737/2266).
- [x] `docs/DECISION_LOG.md` (D001–D045).

## Em andamento

- Nada em execução. A Fase 3 depende de uma decisão de produto: **quais `TIPO_FOLHA` compõem a "folha mensal"**
  (não há dicionário oficial; o conjunto será nomeado, versionado e exibido).

## Pendências (próximas fases)

- Fase 3: staging tipado (`MATRICULA` texto, valores `Decimal`), `registros_na_chave`, Parquet por competência
  com builds imutáveis e `_meta`, views DuckDB, validações, idempotência, linhagem, relatório de qualidade.
- Fase 3: definir `folha_mensal@1` e demais conjuntos (complementos, eventuais) com o usuário.
- Fase 3: mapeamento `SIGLA_UA` → órgão/área (`mapeamento_ua` v001), com confiança e evidência.
- Fase 3: pedido LAI (Casa Civil/IplanRio) por dicionário, domínio de `TIPO_FOLHA` e formato de `SIGLA_UA`.
- Fases 4–9: API analítica, frontend, módulos analíticos, monitoramento/investigações, qualidade, Rio Copilot.
- Operação: agendar a coleta diária (`register_schedule.ps1 -Apply`) — não executado ainda.
- Operação: inspeção diária reprocessa as 70 competências; avaliar inspeção apenas de arquivos novos/alterados.

## Problemas abertos

- `TIPO_FOLHA` e `SIGLA_UA` sem documentação oficial (D041) — mitigado por conjuntos versionados e pedido LAI.
- Natureza dos excedentes de chave (1.013/1.574) não determinável pela fonte: preservados e marcados, nunca
  consolidados silenciosamente.

## Decisões recentes

- `docs/DECISION_LOG.md`: D001–D045. Destaques: D036/D037/D045 (privacidade e integridade da inspeção),
  D038 (taxa imprevisível, concorrência 4), D039 (backfill separado), D044 (`MATRICULA` texto).
