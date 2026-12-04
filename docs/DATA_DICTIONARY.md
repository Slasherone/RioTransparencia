# DATA_DICTIONARY.md — Dicionário de dados

> Atualizado em 2026-12-04 (Fase 8). Versão do dicionário: **1**.
> Fonte de verdade: `src/riotransparencia/api/dicionario.py`.
> Interface: `#/dicionario` · API: `GET /api/dicionario`.

Este documento descreve o schema real do pipeline. Campos sensíveis (nome,
matrícula) são **metadados de schema**: nenhum valor é exposto por esta rota
ou por rotas agregadas.

## 1. Camadas

| Camada | Onde vive | Mutabilidade |
| --- | --- | --- |
| `fonte` | CSV oficial em `data/raw/` | imutável (só acrescenta versões) |
| `staging` | Parquet em `data/processed/staging/` | reconstruível |
| `fato` | Parquet em `data/parquet/fact_pagamento/` | versionado por run |
| `semantico` | views DuckDB + configurações versionadas | versionado com o código |

## 2. Campos da fonte (CSV oficial)

| Campo | Tipo | Descrição | Limitações | Sensível |
| --- | --- | --- | --- | --- |
| `NOME` | texto | Nome associado à matrícula na folha. | Pode ter grafias diferentes; não é chave. | **sim** |
| `MATRICULA` | texto | Identificador oficial da folha. | Não prova pessoa natural; pode ter vários registros; zeros à esquerda preservados (D044). | **sim** |
| `SIGLA_UA` | texto | Sigla da unidade administrativa. | Texto livre; o mapeamento para órgão/área é próprio e não oficial. | não |
| `TIPO_FOLHA` | texto | Tipo de folha. | Domínio aberto, sem dicionário oficial; pode estar truncado em 20 caracteres. | não |
| `REMUNERAÇÃO BRUTA` | decimal (texto) | Remuneração bruta. | Valor oficial independente; não é a base do teto. | não |
| `DESCONTOS DE PREVIDÊNCIA` | decimal (texto) | Desconto previdenciário. | Convertido para Decimal(14,2). | não |
| `DESCONTOS DE IR` | decimal (texto) | Desconto de IR. | Convertido para Decimal(14,2). | não |
| `OUTROS DESCONTOS` | decimal (texto) | Outros descontos. | Convertido para Decimal(14,2). | não |
| `DESCONTOS EXCEDENTE DE TETO` | decimal (texto) | Desconto excedente de teto. | É um desconto reportado, não o teto. | não |
| `REMUNERAÇÃO LÍQUIDA` | decimal (texto) | Remuneração líquida. | Pode ser negativa; preservada e marcada (D048). | não |

## 3. Campos do staging

| Campo | Tipo | Origem | Transformação | Observação |
| --- | --- | --- | --- | --- |
| `competencia` | inteiro AAAAMM | nome do arquivo | materializada na linha e no path | nunca inferida do conteúdo |
| `source_line` | inteiro | posição física | preservada | identidade física com o SHA |
| `arquivo_sha256` | texto (64 hex) | hash do CSV | preservado | muda se a fonte substituir o arquivo |
| `arquivo_nome` | texto | nome do CSV | preservado | — |
| `matricula_raw` | texto | `MATRICULA` | cópia literal | preserva zeros e formatos inválidos |
| `matricula` | texto | `MATRICULA` | cópia | mesma semântica; não é chave única |
| `nome` | texto | `NOME` | cópia | **sensível** |
| `sigla_ua` | texto | `SIGLA_UA` | cópia | sem normalização silenciosa |
| `tipo_folha` | texto | `TIPO_FOLHA` | cópia | domínio aberto |
| `bruto_raw` … `liquido_raw` | texto | colunas monetárias | cópia literal | base da duplicidade exata |
| `valor_bruto` … `valor_liquido` | decimal(14,2) | colunas monetárias | vírgula → ponto; tipagem | `valor_liquido` pode ser negativo |
| `matricula_formato_invalido` | booleano | derivado | marca formato inválido | não corrige o valor |
| `aspa_literal` | booleano | derivado | marca aspas da fonte | a fonte não usa quoting |
| `source_file` | texto | caminho do bruto | preservado | linhagem |

## 4. Campos do fato

| Campo | Tipo | Descrição | Observação |
| --- | --- | --- | --- |
| `etl_run_id` | texto | Build que publicou a linha. | Não é dado da fonte. |
| `registros_na_chave` | inteiro | Registros na chave `(matricula, sigla_ua, tipo_folha)`. | Chave aproximada. |
| `multiplos_registros` | booleano | Indica chave com mais de um registro. | Preservado e sinalizado. |
| `dup_exata_grupo` | texto | Hash dos 10 campos brutos. | Só para grupos com 2+ membros. |
| `dup_primario` | booleano | Registro de menor `source_line` no grupo. | Escolha determinística para somas. |

## 5. Campos semânticos

| Campo | Origem | Descrição |
| --- | --- | --- |
| `conjunto_id` / `conjunto_versao` | `etl/versions.py` | Conjunto nomeado e versionado (`folha_mensal@1`, `complementos@1`). |
| `orgao` | `mapeamento_ua@1` | Órgão derivado de `SIGLA_UA`, com confiança. |
| `area` | `mapeamento_ua@1` | Área analítica (Saúde, Educação, Administração, Outros, Não classificado). |
| `registro_id` | derivado | `competencia:sha8:source_line`; identidade do registro. |
| `vinculo_id` | derivado | Hash de `(matricula, sigla_ua)`; vínculo observado, não empregatício. |

## 6. Regras de privacidade

- `NOME` e `MATRICULA` nunca aparecem em rotas agregadas.
- `#/dicionario`, `#/qualidade`, `#/etl`, `#/linhagem`, `#/indicadores` e
  `#/metodologia` operam apenas com metadados.
- Portas detalhadas (`#/ranking`, `#/perfil`, `#/comparacoes`, `#/anomalias`)
  exigem ação explícita e respondem com `Cache-Control: no-store`.
- O backend roda com `--no-access-log` para não gravar matrícula de query
  string no stdout.

## 7. Como consultar

```powershell
# Dicionário completo
Invoke-RestMethod http://127.0.0.1:8000/api/dicionario

# Um campo específico (a rota devolve a lista completa; filtre no cliente)
Invoke-RestMethod http://127.0.0.1:8000/api/dicionario |
  Select-Object -ExpandProperty campos |
  Where-Object campo -eq 'MATRICULA'
```
