# TESTING.md — Estratégia e execução de testes

> Atualizado em 2026-12-04 (Fase 8). Nenhum teste usa dados reais de pessoas:
> as bases são sintéticas e construídas pelo próprio pipeline ETL.

## 1. Como executar

```powershell
# Suíte completa
.\scripts\run_tests.ps1

# Ou diretamente
.\.venv\Scripts\python.exe -m pytest -q

# Lint
.\.venv\Scripts\python.exe -m ruff check src tests

# Um arquivo
.\.venv\Scripts\python.exe -m pytest tests\test_qualidade_fase8.py -q
```

## 2. Camadas de teste

| Camada | Exemplos | O que valida |
| --- | --- | --- |
| Unitário puro | `tests/test_analytics_*.py` | IQR, z-score, IPCA, teto, mapeamento, timeline |
| Integração ETL | `tests/test_etl_pipeline.py` | parse, staging, build, validação, publicação, idempotência |
| API de metadados | `tests/test_api_metadata.py` | contratos, paginação, tolerância a falhas, privacidade |
| API analítica | `tests/test_api_analytics_*.py` | resumo, série, ranking, comparação, anomalias, teto, perfil |
| Operacional | `tests/test_investigacoes_api.py`, `test_monitoramento_api.py` | SQLite, evidências, regras, alertas, Central |
| Fase 8 | `tests/test_qualidade_fase8.py` | indicadores de qualidade, auditoria ETL, dicionário, linhagem, registro |
| Frontend estático | `tests/test_web_static.py` | offline, vendor, `/api/*` não sombreado |
| E2E (Fase 10) | `tests/e2e/` | navegação, filtros, gráficos, tabelas, drawers, exportações |

## 3. Fixtures sintéticas

- `tests/analytics_fixtures.py` cria CSVs inventados, registra no SQLite e
  publica Parquet pelo pipeline real (`etl.run.build`).
- `tests/conftest.py` isola cada teste em `tmp_path` e fecha sessões DuckDB no
  teardown.
- `tests/test_qualidade_fase8.py` adiciona inspeções agregadas sintéticas para
  exercitar integridade, completude, schema e cobertura.
- Nenhum fixture lê `data/` real.

## 4. Guardas de privacidade

- `test_api_metadata.py` usa sentinelas (`MARIA_SINTETICA_SOUZA`,
  `99887766`) e verifica que elas não aparecem no corpo das rotas agregadas.
- Verifica também que nenhuma chave proibida (`nome`, `matricula`, `valor`,
  `remuneracao`, etc.) existe no JSON, em nenhum nível.
- `test_web_static.py` garante que o frontend não referencia recurso externo.
- Rotas detalhadas têm teste de `Cache-Control: no-store`.

## 5. Cobertura atual

A suíte cobre ingestão, ETL (T01–T33), metadados, analítica, comparação,
timeline, IPCA, configurações versionadas, investigações, monitoramento,
qualidade completa, auditoria ETL, dicionário, linhagem, paginação/ordenação e
detalhes individuais (concentração/supersalários/anomalias), área em
concentração, nome no Perfil e guardas do frontend (offline, links sem
`data-nav` solto, tabelas sem altura fixa em `vh`).

O número exato de testes é o reportado pelo `pytest` no momento da execução;
não há meta de percentual de cobertura configurada (`pytest-cov` é opcional).

## 6. E2E com Playwright (Fase 10 — implementado)

```powershell
# Já instalado no ambiente; para reinstalar:
.\.venv\Scripts\python.exe -m pip install playwright pytest-playwright
.\.venv\Scripts\python.exe -m playwright install chromium

# Executar
.\.venv\Scripts\python.exe -m pytest tests\e2e -q
```

Os testes E2E sobem a API em thread com uma base sintética e validam:
navegação principal, qualidade com indicadores, auditoria ETL, dicionário,
linhagem, registro de indicadores, Copilot desligado, exportação CSV
(download), rota inicial Rankings, recolhimento de Sidebar/filtros, expansão
de grupos, hubs/abas, links corrigidos, ordenação/paginação do Ranking, clique
em linha detalhada → Perfil via handoff em memória (sem matrícula na URL ou
storage), busca em Supersalários via POST e detalhe de Anomalias. Também falham
se houver exceção JavaScript (`pageerror`).

Não usam dados reais. A suíte completa (`pytest -q`) inclui os E2E.

## 7. O que não está coberto

- Viewport responsivo automatizado antes da Fase 10.
- Teste de carga/estresse com 70 competências reais.
- Validação visual pixel a pixel.
- Copilot com modelo real quando não há runtime local configurado (Fase 9
  entrega testes mockados; a validação real depende do ambiente).

## 8. Critério de aceite

- `pytest` verde;
- `ruff check src tests` limpo;
- nenhuma rota agregada expondo dado pessoal;
- nenhum recurso externo no frontend;
- documentação atualizada com o comportamento real.
