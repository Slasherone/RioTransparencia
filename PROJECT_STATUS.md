# PROJECT_STATUS

Atualizado em: 2026-12-17

## Fase atual

**Fases 1–10 concluídas; Fase 11 entregue na branch de trabalho.** A Fase 11 reorganizou a
navegação (Sidebar/filtros recolhíveis, grupos expansíveis, hubs com abas e rota inicial
Rankings), corrigiu os links com `data-nav` sem valor, removeu alturas fixas das tabelas e
entregou portas detalhadas paginadas/ordenáveis para Ranking, Concentração, Supersalários
(incluindo busca local via POST) e Anomalias, além do Perfil com nome observado e handoff
em memória.

**Próximo:** manutenção e evolução. A validação do Copilot com modelo real depende de
runtime local (Ollama/LM Studio); o agendamento permanece pronto/documentado, sem ativação
automática (D054).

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

### Fase 6 — Módulos analíticos (primeira entrega)
- [x] `analytics/`: `teto_municipal@1` por vigência (2026 marcado presumido), IQR/z-score puros e
      `mapeamento_ua@1` para `SIGLA_UA` (confiança, inferência sinalizada e evidência).
- [x] API: `/analytics/supersalarios`, `/anomalias` (+ registros detalhados), `/teto`, `/perfil` (portas D023),
      `/analytics/orgaos` e `/analytics/evolucao-orgao`, além do filtro `area=` em resumo/serie/ranking/supersalários.
- [x] Teto 202610 `folha_mensal`: **759 acima**, **344 com desconto excedente**, 297 na interseção — conferido no DuckDB.
- [x] Evidência de que a base do teto não é o bruto: 462 acima **sem** desconto e 47 com desconto **abaixo** do teto (D055, §6.4).
- [x] Anomalias 202610: IQR 4.767 (4,77%) e z-score 3 1.727 (1,73%), duas caudas, outlier ≠ irregularidade (D056).
- [x] Sessão DuckDB resiliente: `close` idempotente, reabertura + retry único, 503 com `avisos` em falha dupla.
- [x] Mapeamento medido: Saúde 23,75% da base (15,5% alta + 8,2% inferida), Educação 51,95%,
      Não classificado 6,29% (3.983 unidades sem evidência) — §6.5.
- [x] Em `202610/folha_mensal`: Saúde 27.184 registros (27,23%) e R$ 163,7 mi; não classificado 8.718 (8,73%).
- [x] Telas `#/supersalarios`, `#/anomalias`, `#/teto`, `#/perfil` e `#/orgaos`; seletor inicial
      "Prefeitura inteira × Saúde"; filtro de área com badge de inferência e explicação quando inativo.
- [x] Metodologia atualizada (teto por vigência, métodos de anomalia, faixas analíticas, mapeamento próprio).

### Fase 6 — Segunda entrega (comparações, timeline, IPCA e faixas)
- [x] **Views de apoio:** `v_unidade`, `v_vinculo_competencia` e `v_matricula_competencia` em
      `etl/views.py`, sobre `v_folha_conjunto`, sem materialização e sem join de mapeamento (D058).
- [x] **`GET /api/analytics/comparacao`:** grupo `orgao|area|geral`, métrica bruta/líquida,
      posição/percentil, mediana/média/percentis e diferenças vs mediana. Grupos com menos de
      `k_minimo` (padrão 5) **registros e matrículas distintas** têm estatísticas suprimidas e
      `suficiente=false` (D059).
- [x] **`GET /api/analytics/timeline`:** primeira/última observação, mudanças de unidade e de tipo
      de folha, lacunas, variações acima de limiar configurável e múltiplos vínculos. Ausência de
      registro nunca é desligamento (D060).
- [x] **IPCA:** módulo `analytics/ipca.py` (SIDRA 1737/2266), série local em
      `data/metadata/ipca/serie.json`, `precos=nominal|real` e `referencia` em `serie`,
      `evolucao-tipo` e `evolucao-orgao`; fallback nominal com aviso (D061). Scripts
      `update_ipca.ps1` e `ipca_status.ps1`.
- [x] **Série real do IPCA obtida em 2026-11-27:** 240 competências (200611–202610),
      SHA-256 `94079da4…f7585`; correção real conferida contra o fator não arredondado,
      com delta máximo de **0 centavo** em 70 competências.
- [x] **Faixas configuráveis:** tabela `configuracoes` no SQLite, `GET/PUT /api/configuracoes/faixas`,
      validação 1–10 valores crescentes, versão e timestamps (D062); editor nas telas de
      Supersalários e Distribuição.
- [x] **Frontend:** painéis de comparação e timeline no perfil; nova rota `#/comparacoes`; controles
      Nominal/Corrigido (IPCA) em Remunerações e Órgãos; barra/editor de faixas; metodologia com as
      quatro seções novas. Nenhuma matrícula vai para URL, `localStorage` ou `sessionStorage`.
- [x] **Privacidade das portas detalhadas:** `Cache-Control: no-store` em perfil/comparação/
      timeline/ranking/anomalias; `run_backend.ps1` usa `--no-access-log` para não gravar a
      matrícula da query string no stdout (D064). A interface não grava o identificador em URL,
      `localStorage` ou `sessionStorage`. Limitação: o histórico de rede do navegador local ainda
      vê a requisição.
- [x] **Testes:** 374 testes passando (305 anteriores + 69 novos); `ruff check src tests` limpo.
      Novos testes cobrem views, timeline pura, IPCA (parsing/fator/fallback), comparação com
      supressão por k (registros e matrículas), validação de faixas, correção real nas três rotas
      históricas, `no-store` nas portas detalhadas e guarda do `--no-access-log`.
- [x] **Validação em navegador (dados reais, local):** `#/comparacoes` com matrícula real carregou
      comparação + timeline (6 eventos), sem erro de console e sem matrícula na URL; editor de
      faixas abriu e fechou sem erro. O fallback do IPCA foi validado por TestClient sintético e
      por simulação de resposta nominal no navegador; após a coleta da série real, a tela exibe
      `correcao.tipo=real`.
- [x] **Desempenho medido (70 competências):** comparação 511–677 ms na primeira consulta e 0 ms no
      cache; timeline 396 ms; série de 70 pontos ~1,0 s.
- [x] Correção de bug de integração: `distribuicao.js` usava `faixasParam` sem importar; o `catch`
      mascarava o erro como “configuração indisponível”. Import corrigido e revalidado no navegador.

### Fase 7 — Investigações persistentes (primeira entrega)
- [x] **Schema SQLite:** `investigacoes`, `investigacao_evidencias`, `investigacao_comentarios`,
      `investigacao_documentos` e `investigacao_historico`; migração `SCHEMA_VERSION=3` (D065).
- [x] **API:** `GET/POST /api/investigacoes`, `GET/PATCH /{id}`, comentários, evidências,
      documentos, revalidação, `/impactos` e dossiê (`html|csv|pdf`).
- [x] **Evidência é referência:** competência, SHA-256 do arquivo, `source_line`, build, critério,
      resultado e valor opcional; nenhuma linha da folha é copiada (D065).
- [x] **Revalidação explícita:** compara o SHA registrado com `etl_competencia` (fallback `files`);
      estados `ok|alterado|ausente|sem_referencia`; conclusões nunca são sobrescritas (D066).
- [x] **Impacto agregado:** `/api/investigacoes/impactos` lista investigações com evidências
      alteradas/ausentes.
- [x] **Dossiê:** HTML, CSV, PDF e XLSX locais com identificação, evidências, SHA, base/build,
      comentários, documentos, histórico, conclusões, metodologia e limitações. `reportlab` e
      `openpyxl` foram autorizados e instalados; a rota mantém fallback 503 em ambientes sem as
      bibliotecas (D067).
- [x] **Frontend:** rota `#/investigacoes`, lista com KPIs/filtros, criação em drawer, detalhe,
      edição, evidências com “Usar SHA atual” e “Revalidar”, comentários, documentos e dossiê
      HTML/CSV/PDF/XLSX. Somente o ID interno vai para a URL; conteúdo humano não é persistido
      no navegador.
- [x] **Testes:** 20 novos testes de API/schema; `ruff` limpo.
- [x] **Validação em navegador (base sintética em `data/tmp/qa_invest`):** detalhe com impacto,
      revalidação explícita, botões de dossiê, PDF/Excel disponíveis e zero erro de console não
      esperado.

### Fase 7 — Monitoramento, alertas e Central (segunda entrega)
- [x] **Schema SQLite:** `favoritos`, `regras_alerta`, `regras_alerta_historico` e `alertas`
      (`SCHEMA_VERSION=4`), com regras padrão e parâmetros versionados (D068–D069).
- [x] **Fonte:** `GET /api/monitoramento/fonte` com competências, lacunas, falhas de coleta,
      falhas de ETL e problemas de qualidade/integridade; tolerante a banco/inspeções ausentes.
- [x] **Institucional:** `GET /api/monitoramento/institucional` compara soma bruta e registros
      por órgão com a competência anterior, com participação e ordenação por variação.
- [x] **Favoritos/individual:** CRUD de favoritos (`matricula`/`orgao`) e painel individual com
      última competência, bruto/líquido e variação; matrícula é referência local e não vai para URL.
- [x] **Regras:** quatro regras padrão (variação por órgão, falha de coleta, falha de ETL,
      qualidade), `GET/PUT` com versão e histórico.
- [x] **Alertas:** avaliação sob demanda, upsert sem duplicar e status `novo|lido|arquivado`;
      critério, valor, referência e severidade explícitos.
- [x] **Central:** `GET /api/monitoramento/central` compõe variações institucionais,
      supersalários, anomalias IQR, saúde da fonte e alertas; cada achado tem confiança,
      limitações, hipóteses e ação “criar investigação” (D070).
- [x] **Frontend:** `#/monitoramento` com fonte, institucional, favoritos/individual, alertas e
      regras; `#/central` com cards de achados e abertura do drawer de investigação pré-preenchido.
      Conteúdo humano/favoritos não é persistido no navegador.
- [x] **Testes:** 9 testes de monitoramento; suíte total em **403 passando**; `ruff` limpo.
- [x] **Validação em navegador (dados reais, local):** `#/monitoramento` e `#/central` carregaram
      sem erro de console; 19 achados na Central; “Criar investigação” abriu o drawer com título
      pré-preenchido; `localStorage` vazio e URL sem matrícula.

### Fase 8 — Qualidade, dicionário, linhagem e documentação
- [x] **Registro versionado de indicadores:** `analytics/indicators.py` (22 indicadores,
  `id@versao`, nível, categoria, fórmula, conjunto, política de duplicidade, IPCA e
  limitações); `GET /api/indicadores`, `GET /api/indicadores/{id}` e tela `#/indicadores`.
- [x] **Qualidade completa:** `QualidadeService` avalia integridade, completude, unicidade,
  consistência contábil, atualidade, estabilidade de schema e cobertura histórica, além da
  visão por coluna. `GET /api/qualidade` mantém os campos anteriores e adiciona
  `indicadores`/`colunas`; tela `#/qualidade` atualizada.
- [x] **Auditoria do ETL:** `GET /api/etl/auditoria`, `GET /api/etl/auditoria/{run_id}` e
  tela `#/etl`; lê `etl_runs`/`etl_competencia` e confere o ponteiro publicado (70/70
  consistentes na base real). Somente leitura, não dispara ETL.
- [x] **Dicionário de dados:** `GET /api/dicionario` (33 campos, quatro camadas) e tela
  `#/dicionario`, com tipo, origem, transformações, limitações e marcação de sensibilidade.
- [x] **Linhagem navegável:** `GET /api/linhagem?competencia=AAAAMM` e tela `#/linhagem`;
  cadeia fonte → bruto → inspeção → staging → build → publicação → SQLite, com caminhos
  relativos e conferência de divergência.
- [x] **Documentos:** `docs/METHODOLOGY.md`, `docs/DATA_DICTIONARY.md`, `docs/ETL.md`,
  `docs/SECURITY.md`, `docs/TESTING.md`, `docs/USER_GUIDE.md`, `docs/ROADMAP.md` e
  `CHANGELOG.md`; README atualizado.
- [x] **Testes:** 8 novos testes em `tests/test_qualidade_fase8.py` (qualidade, privacidade,
  auditoria, dicionário, linhagem e registro); suíte total em **414 passando**; `ruff` limpo.
- [x] **Validação local:** smoke test com a base real confirmou 7 indicadores de qualidade,
  22 indicadores no registro, 33 campos no dicionário, 7/7 etapas de linhagem presentes e
  70/70 publicações consistentes no run real.

### Fase 9 — Rio Copilot local
- [x] **Pacote `copilot/`:** configuração versionada no SQLite (`copilot_config`), cliente
  OpenAI-compatible via `httpx`, catálogo fechado de 11 ferramentas e laço com limite de
  iterações.
- [x] **Segurança:** endpoint local por padrão (127.0.0.1/localhost/::1); remoto exige
  `permitir_remoto=true`; desligado por padrão; sem SQL; sem escrita; sem modo detalhado;
  histórico limitado a 6 mensagens `user|assistant`; chave nunca devolvida pela API.
- [x] **API:** `GET /api/copilot/status`, `GET/PUT /api/copilot/config`,
  `GET /api/copilot/ferramentas`, `POST /api/copilot/chat`; rotas sob `no-store`.
- [x] **Ferramentas:** resumo, série, órgãos, anomalias, teto, concentração, composição,
  qualidade, fonte e registro de indicadores. Nenhuma ferramenta de ranking/perfil/
  comparação/timeline/registros individuais.
- [x] **Frontend:** `#/copilot` com configuração, chat, chips de ferramentas e avisos de
  privacidade; conversa não persistida no navegador.
- [x] **Testes:** 10 testes em `tests/test_copilot.py` com cliente mock; nenhuma chamada
  externa. Suíte total em **424 passando**; `ruff` limpo.
- [ ] **Validação com modelo real:** depende de Ollama/LM Studio ativo e modelo baixado
  (decisão 3c). Implementação e testes mock concluídos.

### Fase 10 — Finalização
- [x] **Exportações gerais:** `POST /api/exportacoes` e
  `GET /api/exportacoes/indicadores`; 12 indicadores agregados em CSV/XLSX/PDF, com
  metadados, fórmula e limitações. Tela `#/exportacoes`. Indicadores detalhados
  (ranking/perfil) são rejeitados.
- [x] **Backups/restauração:** `riotransparencia.ops.backup` usa o backup online do SQLite
  (WAL), copia metadata/parquet/_meta/reports/documents, grava manifesto com SHA-256 e
  valida `PRAGMA integrity_check`; restauração em diretório novo, sem sobrescrever a base.
  Scripts `backup.ps1` e `restore.ps1`.
- [x] **GC:** `riotransparencia.ops.gc` preserva o run publicado e o SHA vigente, mantém
  N builds/stagings recentes e nunca toca `_meta`; `gc_builds.ps1` é dry-run por padrão.
- [x] **Playwright/E2E:** `tests/e2e/` sobe a API em thread com base sintética e valida
  navegação, qualidade, ETL, dicionário, linhagem, indicadores, Copilot desligado e
  exportação CSV; falha em exceção JavaScript.
- [x] **Refatoração controlada:** `api/services/analytics.py` dividido em mixins por domínio
  (`analytics_base`, `analytics_agregados`, `analytics_orgaos`, `analytics_risco`,
  `analytics_individuo`) + `analytics_common.py`; a API pública permanece estável e os
  testes analíticos passam sem alteração de contrato.
- [x] **Agendamento:** `register_schedule.ps1` continua dry-run por padrão e documentado;
  nenhuma tarefa foi ativada (D054).
- [x] **Testes:** exportações (7), backup (4), GC (2) e E2E (8). Suíte total em
  **442 passando**; `ruff` limpo.
- [x] **Checklist §24:** coleta, brutos preservados, ETL, base analítica, atualização
  incremental, backend, frontend, módulos analíticos, filtros, gráficos/tabelas com dados
  reais, investigações persistentes, testes, documentação e validação final atendidos;
  agendamento está pronto/documentado, sem ativação por decisão do usuário.

### Fase 11 — Navegação, rankings paginados e recortes detalhados
- [x] **Links corrigidos:** handler global só intercepta `data-nav` com valor; atributos
  soltos removidos das views; testes estáticos e E2E cobrem atalhos e links entre telas.
- [x] **Sidebar e filtros:** sidebar recolhível em trilho (desktop), filtros globais
  recolhíveis com resumo compacto, grupos expansíveis (Análise/Indivíduo abertos por
  padrão), destaque com linha + acento lateral + contador, hubs com abas internas e rota
  inicial `#/rankings`; preferências em `rio:ui:v1` sem dado pessoal.
- [x] **Tabelas:** remoção de alturas fixas em `vh` (scroll natural da página), roving
  tabindex no `keyboardRows` e componente compartilhado `components/registros.js`
  (ordenação, paginação, tabela clicável).
- [x] **Ranking:** `GET /api/analytics/ranking` com `offset`/`total`, página 25–500
  escolhível, ordenação por bruto/líquido/nome/unidade/tipo de folha e clique → Perfil.
- [x] **Concentração:** `area` opcional no agregado e em `/concentracao/registros`
  (top1/top5/top10, limiar p99/p95/p90, empates incluídos); painel “Ver registros”.
- [x] **Supersalários:** `POST /api/analytics/supersalarios/registros` com piso, área,
  tipo de folha, busca local no corpo JSON (sem query string/eco em metadados) e painel
  “Ver registros”.
- [x] **Anomalias:** `/anomalias/registros` com `offset`, ordenação e clique → Perfil.
- [x] **Perfil:** expõe `nome` observado mais recente e `nomes_observados`; handoff em
  memória (`web/js/handoff.js`) sem URL/storage/logs; carga automática.
- [x] **Privacidade:** novas rotas detalhadas em `_DETAIL_PATHS` (`no-store`), fora do
  Copilot e das exportações agregadas; busca via POST e preferências não pessoais.
- [x] **Testes:** suíte completa e E2E Playwright ampliados; `ruff check src tests` limpo.

## Em andamento

- Nada em execução. Fase 11 aguarda validação manual do usuário antes de merge/push.

## Fatos medidos (evidência em `docs/DATA_SOURCES.md` §5–6)

- 10 colunas idênticas em 69/70; `202405` difere só no tipo inferido de `MATRICULA` (1 valor malformado).
- `MATRICULA` é texto: 19–28% com zero à esquerda; como inteiro funde 714/528 identificadores (D044).
- Chave `(MATRICULA, SIGLA_UA, TIPO_FOLHA)` não única: 191.786 chaves com mais de um registro na base.
- Duplicidade exata: 104.036 grupos / 123.791 linhas extras, em 53 de 70 competências; nada removido.
- `bruto − descontos = líquido` não fecha (6.892.981 zeros, 10.411.646 negativos, 0 positivos) — diagnóstico.
- `REMUNERAÇÃO LÍQUIDA` negativa em 10.349 linhas (0,0598%), todas as competências; nenhuma outra coluna (D048).
- `TIPO_FOLHA` truncado em 20 caracteres; 15–31 valores por competência; sem dicionário oficial (D041).
- Comparação contextual: grupo “conjunto inteiro” em 202508 tinha 101.442 registros; grupo por
  órgão/área, 53.149. Tempos medidos na primeira consulta: 511 ms / 677 ms / 586 ms.
- Linha do tempo de uma matrícula real: 56 competências observadas (202101–202508), 5 eventos,
  0 lacunas; 396 ms.

## Pendências

- **Copilot:** validação com modelo real pendente de runtime local (Ollama/LM Studio),
  conforme decisão 3c. Testes mock e guardrails concluídos.
- **Agendamento:** pronto/documentado e dry-run por padrão; ativação depende de autorização
  explícita (D054).
- **Conteúdo externo:** pedido LAI (dicionário, domínio de `TIPO_FOLHA`, árvore de UAs) e
  promoção de `complementos@1` continuam dependendo de terceiros/validação do usuário.
- **Fase 6 (restos):** `v_tipo_folha_catalogo`; associação de possíveis vínculos por nome com
  confiança; composição por rubrica (indisponível na fonte); natureza das parcelas do teto
  (inconclusiva por desenho).
- **IPCA:** a série oficial está local (240 competências); atualizações são manuais
  (`.\scripts\update_ipca.ps1`). Revisões do IBGE não geram histórico de versões — apenas
  novo hash e data de obtenção (evolução planejada).
- **Operação:** agendamento **não configurado por decisão do usuário** (D054) e inspeção incremental pendente.
- **Conteúdo:** pedido LAI (dicionário, domínio de `TIPO_FOLHA`, árvore de UAs do SICI) — resolveria os 226 prefixos.

## Problemas abertos

- Sem dicionário oficial: `TIPO_FOLHA`/`SIGLA_UA` dependem de conjuntos e mapeamentos versionados (D041).
- Natureza dos excedentes de chave não determinável pela fonte: preservados e marcados.
- `complementos@1` aguarda validação do usuário para deixar de ser `proposto`.
- Comparação e timeline são **observacionais**: não controlam cargo, função ou situação funcional;
  grupos abaixo de k são suprimidos.
- IPCA pode ter revisões do IBGE; a série local guarda hash e data de obtenção, mas não um histórico
  de versões (evolução planejada no `DATA_MODEL` §17.2).
- Dossiê PDF/XLSX usa dependências opcionais autorizadas (`reportlab`/`openpyxl`); em ambiente
  sem elas, o formato responde 503. HTML/CSV permanecem independentes.
- Documentos de investigação são metadados; o módulo não copia o arquivo nem valida seu conteúdo
  além do SHA informado.

## Testes e qualidade

- `pytest tests`: suíte completa verde (inclui E2E Playwright); após os ajustes da revisão
  independente, `tests/test_exportacoes.py`, `tests/test_api_analytics_perfil.py`,
  `tests/test_api_analytics_recortes.py`, `tests/test_web_static.py` e os **17 E2E**
  foram reexecutados com sucesso; `ruff check src tests` limpo.
- Cobertura: ingestão, ETL (T01–T33), API de metadados, analítica (resumo a perfil), comparação,
  timeline, IPCA (parsing/fator/armazenamento/fallback), configurações versionadas, investigações
  (CRUD, evidências, revalidação, impacto, dossiê), recuperação de sessão DuckDB, base/health,
  qualidade completa, auditoria ETL, dicionário, linhagem, registro de indicadores, Copilot
  (configuração, guardrails e ferramentas com cliente mock), exportações, backup/restauração,
  GC, paginação/ordenação e detalhes de ranking/concentração/supersalários/anomalias, área em
  concentração, handoff em memória no Perfil, E2E Playwright e guardas do frontend (offline,
  links sem `data-nav` solto e tabelas sem altura fixa em `vh`).
- Navegador: validação local em `#/comparacoes`, `#/distribuicao`, `#/monitoramento` e
  `#/central`; as novas telas `#/etl`, `#/indicadores`, `#/dicionario` e `#/linhagem` foram
  validadas por parse de módulo e smoke test de API. **A validação visual/E2E automatizada
  entra na Fase 10 (Playwright).**

## Decisões recentes

- `docs/DECISION_LOG.md`: D001–D084.
