# ETL.md — Pipeline de coleta, tratamento e publicação

> Atualizado em 2026-12-04 (Fase 8). Complementa `docs/ARCHITECTURE.md` e
> `docs/DATA_MODEL.md`. Comandos reais e artefatos verificáveis.

## 1. Visão geral

```text
fonte oficial (catálogo + CSV)
  → ingest catalog / update / inspect
    → data/raw/ (imutável) + versions/ + inspection_<AAAAMM>.json
      → etl parse (staging tipado)
        → data/processed/staging/competencia=.../sha=.../registros.parquet
          → etl build (flags, duplicidade, reconciliação)
            → data/parquet/fact_pagamento/competencia=.../run=.../data.parquet
              → etl validate / publish
                → data/parquet/_meta/competencia/data.parquet (ponteiro atômico)
                  → views DuckDB → API → frontend
```

## 2. Comandos

```powershell
# Coleta e inspeção (manual; agendamento é dry-run por padrão)
.\scripts\update_data.ps1
.\scripts\update_data.ps1 -Concurrency 4 -Force

# ETL completo (todas as competências registradas)
.\.venv\Scripts\python.exe -m riotransparencia.etl build

# Status do ETL
.\.venv\Scripts\python.exe -m riotransparencia.etl status

# IPCA (série oficial; opcional para correção real)
.\scripts\update_ipca.ps1
.\scripts\ipca_status.ps1
```

## 3. Etapas e artefatos

| Etapa | Entrada | Saída | Mutabilidade |
| --- | --- | --- | --- |
| `catalog` | HTML do portal | `data/metadata/catalog_latest.json`, snapshot datado | append |
| `update` | catálogo | `data/raw/<ano>/<mês>/ArquivoTC<AAAAMM>.csv` + `versions/` + SQLite | bruto imutável |
| `inspect` | CSV bruto | `data/metadata/inspection_<AAAAMM>.json` | imutável |
| `parse` | CSV bruto + SHA | staging Parquet UTF-8 | reconstruível |
| `build` | staging | fato Parquet + manifest + qualidade | versionado por run |
| `validate` | staging/fato | relatório de qualidade | derivado |
| `publish` | build validado | `_meta/competencia/data.parquet` + SQLite | atômico |

## 4. Regras de integridade

1. **CSV bruto nunca é modificado.** A cópia de leitura remove apenas linhas
   em branco, contabilizando-as (D045).
2. **`MATRICULA` é texto** (D044); zeros à esquerda são preservados.
3. **Parsing estrito:** `quote_char=None`, sem `truncate_ragged_lines`
   silencioso, `errors="replace"` proibido (D008/D037).
4. **Fail-closed por competência:** 10 colunas, linhas, SHA e formato
   monetário. O desvio contábil é diagnóstico, não bloqueia (D034).
5. **Duplicidades preservadas:** duplicidade exata e multiplicidade de chave
   são marcadas, nunca removidas (D027/D049).
6. **Publicação atômica:** o ponteiro `_meta/competencia/data.parquet` é o
   único artefato que define o estado publicado. Enquanto ele não muda,
   leitores veem a versão anterior.
7. **Build imutável:** novo run não sobrescreve o anterior; o staging é
   endereçado por SHA.

## 5. Idempotência

- `build` compara o fingerprint do input e o SHA do arquivo; se nada mudou,
  retorna `unchanged` sem republicar.
- Segunda execução do build completo foi medida em ~2,4 s contra ~82,7 s da
  primeira (70 competências).
- `etl_runs` e `etl_competencia` registram cada execução; a auditoria lê esses
  registros.

## 6. Schema e versionamento

| Versão | Valor | Onde |
| --- | ---: | --- |
| `ETL_VERSION` | 1.0.0 | `etl/versions.py`, manifest, `etl_runs` |
| `LAYOUT_VERSION` | 1 | manifest, `etl_runs` |
| `STAGING_SCHEMA_VERSION` | 1 | manifest, `etl_runs` |
| Schema do SQLite operacional | 4 | `db/bootstrap.py` |

Mudanças de coluna/tipo exigem nova versão; o fingerprint detecta drift.

## 7. Qualidade e auditoria

- `GET /api/etl/auditoria` lista runs (status, versões, competências, duração,
  falhas).
- `GET /api/etl/auditoria/{run_id}` mostra competências e compara o ponteiro
  publicado com `etl_competencia`.
- `GET /api/qualidade` avalia integridade, completude, unicidade,
  consistência, atualidade, estabilidade de schema e cobertura histórica.
- `GET /api/linhagem?competencia=AAAAMM` mostra a cadeia física da competência.
- `#/etl`, `#/qualidade` e `#/linhagem` expõem esses dados na interface.

## 8. Diagnóstico rápido

| Sintoma | Verificação |
| --- | --- |
| build não muda | `etl status`; comparar SHA/fingerprint |
| competência falhou | `etl_runs.error`, `etl_competencia.motivo_falha` |
| API sem dados | `data/parquet/_meta/competencia/data.parquet` existe? |
| cache DuckDB velho | reiniciar o processo; sessão é em memória |
| qualidade sem inspeção | `data/metadata/inspection_<AAAAMM>.json` existe? |
| linhagem com etapa ausente | conferir `raw/`, `processed/staging/`, `fact_pagamento/` |

## 9. O que o ETL não faz

- Não baixa da fonte (isso é `ingest`).
- Não serve consultas (isso é `analytics`/`api`).
- Não corrige valores oficiais: apenas tipa, marca e publica.
- Não resolve a natureza dos tipos de folha nem das parcelas do teto.
