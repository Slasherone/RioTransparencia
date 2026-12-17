# Rio Transparência

Plataforma **local** de Business Intelligence, análise e investigação da folha de pagamento da
Prefeitura do Rio de Janeiro.

- Fonte oficial: <https://jeap.rio.rj.gov.br/contrachequeapi/transparencia>
- Processamento 100% local: nenhum dado pessoal sai desta máquina.
- Ferramenta de análise e investigação: remunerações elevadas, anomalias estatísticas e
  possíveis extrapolações de teto são **hipóteses investigativas**, não conclusões de
  irregularidade.

## Stack

Python 3.11+ · FastAPI · Pydantic · Polars · DuckDB · Parquet · SQLite · HTML/CSS/JS · Apache ECharts · ReportLab · openpyxl

## Início rápido (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1        # cria o ambiente virtual e instala as dependências
powershell -ExecutionPolicy Bypass -File .\scripts\run_backend.ps1  # API em http://127.0.0.1:8000 (docs em /docs)
powershell -ExecutionPolicy Bypass -File .\scripts\run_tests.ps1    # suíte de testes
powershell -ExecutionPolicy Bypass -File .\scripts\update_data.ps1  # catálogo + coleta incremental + inspeção
powershell -ExecutionPolicy Bypass -File .\scripts\update_ipca.ps1  # série oficial do IPCA (correção opcional)
.\scripts\backup.ps1       # backup local (SQLite WAL + metadados + relatórios)
.\scripts\restore.ps1 -Backup data\backups\backup_<timestamp>
.\scripts\gc_builds.ps1    # dry-run; use -Aplicar para remover builds antigos

# E2E (uma vez, após o setup): baixa o Chromium do Playwright
.\.venv\Scripts\python.exe -m playwright install chromium
```

> Se a política de execução de scripts do Windows estiver habilitada, os comandos podem ser
> chamados diretamente como `.\scripts\setup.ps1`. O `Bypass` acima vale apenas para o
> processo, sem alterar a configuração do sistema.

## Estrutura

```text
src/riotransparencia/   # backend, ingestão, ETL, analítica
web/                    # frontend estático
tests/                  # testes automatizados
scripts/                # automação PowerShell
docs/                   # documentação e decisões
data/                   # dados locais (fora do Git)
```

## Documentação

- `instrucoes_projeto.md` — especificação funcional completa.
- `AGENTS.md` — regras obrigatórias para agentes de IA neste repositório.
- `docs/DATA_SOURCES.md` — fonte oficial, catálogo, formato, schema, grão e limitações.
- `docs/OPERATIONS.md` — coleta, agendamento, IPCA, investigações/dossiês, backup, restauração e diagnóstico.
- `docs/REFERENCIAS_EXTERNAS.md` — dicionário ausente, teto constitucional, série do IPCA.
- `docs/ARCHITECTURE.md` — arquitetura de dados e software.
- `docs/DATA_MODEL.md` — modelo conceitual e físico do armazenamento analítico.
- `docs/ETL.md` — pipeline, artefatos, idempotência, auditoria e diagnóstico.
- `docs/DATA_DICTIONARY.md` — dicionário de dados versionado (fonte, staging, fato e semântico).
- `docs/METHODOLOGY.md` — metodologia dos indicadores analíticos e de qualidade.
- `docs/SECURITY.md` — privacidade, segurança local, logs, backups e limites.
- `docs/TESTING.md` — estratégia e execução de testes.
- `docs/USER_GUIDE.md` — guia de uso das telas e filtros.
- `docs/ROADMAP.md` — fases concluídas, próximas e backlog.
- `docs/DECISION_LOG.md` — decisões técnicas registradas.
- `CHANGELOG.md` — histórico de marcos internos.
- `PROJECT_STATUS.md` — progresso e pendências.

## Rotas novas da Fase 8

- `GET /api/indicadores` e `GET /api/indicadores/{id}` — registro versionado de indicadores.
- `GET /api/qualidade` — indicadores de qualidade e visão por coluna (além do resumo anterior).
- `GET /api/etl/auditoria` e `GET /api/etl/auditoria/{run_id}` — auditoria do ETL.
- `GET /api/dicionario` — dicionário de dados versionado.
- `GET /api/linhagem?competencia=AAAAMM` — cadeia fonte → publicação.

Telas correspondentes: `#/etl`, `#/indicadores`, `#/dicionario` e `#/linhagem`.

## Rio Copilot (Fase 9)

- `GET /api/copilot/status`, `GET/PUT /api/copilot/config`,
  `GET /api/copilot/ferramentas` e `POST /api/copilot/chat`.
- Tela `#/copilot`. Desligado por padrão; endpoint local por padrão; somente
  agregados; sem SQL, escrita ou modo detalhado; conversa não persistida.

## Exportações e finalização (Fase 10)

- `POST /api/exportacoes` e `GET /api/exportacoes/indicadores`; tela
  `#/exportacoes`. Somente indicadores agregados, em CSV/XLSX/PDF, com
  metadados, fórmula e limitações.
- `scripts/backup.ps1`, `scripts/restore.ps1`, `scripts/gc_builds.ps1`.
- E2E Playwright em `tests/e2e/`; refatoração do serviço analítico em mixins.

## Navegação e recortes detalhados (Fase 11)

- Rota inicial `#/rankings`; Sidebar e filtros recolhíveis; grupos expansíveis
  (Análise/Indivíduo abertos por padrão); hubs com abas internas preservando
  as rotas existentes.
- `GET /api/analytics/ranking?offset=&limite=&ordem=` paginado, com `total` e
  ordenação por bruto/líquido/nome/unidade/tipo de folha.
- `GET /api/analytics/concentracao/registros` (recorte `top1|top5|top10`) e
  `area` opcional também no agregado de concentração.
- `POST /api/analytics/supersalarios/registros` com piso, área, tipo de folha
  e busca local no corpo JSON (sem query string/storage/logs).
- `GET /api/analytics/anomalias/registros` com `offset`/`ordem`; clique em
  linhas detalhadas abre o Perfil via handoff em memória (sem matrícula em URL
  ou storage).
