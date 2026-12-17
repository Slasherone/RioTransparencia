# SECURITY.md — Segurança, privacidade e operação local

> Atualizado em 2026-12-17. O Rio Transparência é uma aplicação **local**, de
> usuário único, que processa dados pessoais públicos da folha de pagamento.
> A regra central é: **nenhum dado pessoal sai desta máquina**.

## 1. Modelo de ameaça

| Ativo | Risco | Controle |
| --- | --- | --- |
| CSVs brutos | alteração/corrupção | `data/raw/` imutável; versionamento por SHA-256 |
| Linhas da folha (nome, matrícula, valores) | vazamento por log, URL, storage, API ou LLM externa | rotas agregadas; `no-store`; sem access log; sem storage de matrícula; Copilot local-only |
| Banco operacional | escrita indevida | SQLite separado do analítico; leitura `mode=ro` nas rotas de metadados |
| Investigações e evidências | perda ou alteração silenciosa | histórico, revalidação explícita, conclusões nunca sobrescritas |
| Backups | exposição | armazenados em `data/backups/`, fora do Git, com permissão local |

O sistema não é multiusuário e não deve ser exposto à internet. O bind padrão é
`127.0.0.1:8000`.

## 2. Privacidade por camada

### 2.1 Dados pessoais

São dados pessoais: nome, matrícula, remuneração individual, vínculo
observado, contracheque, identificadores e qualquer combinação reidentificável.

Regras:

- nunca aparecem em rotas agregadas, logs, URL, `localStorage` ou
  `sessionStorage`;
- portas detalhadas (ranking, perfil, comparação, timeline, anomalias com
  registros, concentração detalhada e supersalários detalhados) só são
  alcançáveis por ação explícita do usuário local;
- o backend sobe com `--no-access-log` para não gravar matrícula de query
  string no stdout;
- respostas detalhadas usam `Cache-Control: no-store`;
- a busca livre em supersalários usa `POST` com corpo JSON (sem query string),
  não é ecoada nos metadados da resposta e não é persistida pelo frontend;
- o handoff de matrícula entre listas e Perfil é apenas em memória; recarregar
  a página descarta o alvo. As preferências visuais em `localStorage` contêm
  apenas sidebar/filtros/grupos/tamanho de página, sem dados pessoais;
- a URL da **aplicação** (hash) nunca contém matrícula; a rota detalhada local
  `GET /api/analytics/perfil?matricula=...` ainda recebe o identificador como
  parâmetro de consulta, coberto por `--no-access-log` e visível apenas no
  tráfego/histórico de rede local (limitação residual registrada em D064).

### 2.2 Dicionário, qualidade, ETL e linhagem

Essas rotas expõem apenas metadados: nomes de campos, contagens, taxas, hashes,
caminhos relativos e versões. Nenhum valor de célula é retornado.

### 2.3 Investigações

Evidências são **referências** (competência, SHA-256, `source_line`, build,
critério, resultado), não cópias de linha. O dossiê inclui os metadados e o
histórico; a conclusão é humana.

## 3. API

- Prefixo `/api`; CORS restrito a `localhost`/`127.0.0.1` na porta configurada.
- Erros no formato problem details (`tipo`, `titulo`, `detalhe`, `campo`,
  `correlation_id`).
- Rotas de metadados leem SQLite em `mode=ro` com `PRAGMA query_only`.
- Nenhuma rota aceita SQL arbitrário.
- Limites de paginação e validação Pydantic em requests.
- Dependências opcionais (PDF/XLSX) falham com 503, nunca com resultado
  parcial.

## 4. Frontend

- Estático, servido pelo FastAPI; bibliotecas vendorizadas (ECharts,
  Tabulator), sem CDN.
- `robots.txt` + `noindex`.
- Nenhuma requisição externa; guarda automatizada em `tests/test_web_static.py`.
- Conteúdo humano (investigações, favoritos) não é persistido no navegador.

## 5. Rio Copilot (Fase 9 — implementado)

Regras implementadas em `src/riotransparencia/copilot/`:

- **local-only por padrão**: `base_url` só aceita `127.0.0.1`, `localhost` ou
  `::1`; endpoint remoto exige `permitir_remoto=true` explícito, com aviso na
  interface;
- desligado por padrão; o sistema funciona 100% sem IA;
- a IA não calcula valores financeiros: o backend calcula e entrega o
  resultado por ferramentas controladas;
- catálogo fechado de 11 ferramentas de leitura agregada (resumo, série,
  órgãos, anomalias, teto, concentração, composição, qualidade, fonte,
  indicadores); não há ranking, perfil, comparação, timeline ou registros
  individuais no catálogo;
- sem SQL arbitrário, sem ferramentas de escrita, sem acesso a modo detalhado;
- o histórico aceita apenas papéis `user`/`assistant` (máx. 6 mensagens), é
  limitado em tamanho e não é persistido;
- a chave de API fica no SQLite local e nunca é devolvida pela API;
- resposta cita competência, conjunto e limitações; o envelope
  `ferramentas` mostra o que foi acionado;
- timeout, `max_tokens` e `max_iteracoes` são configuráveis e validados.

Riscos residuais: um endpoint remoto autorizado explicitamente pode receber os
agregados enviados no prompt; o operador deve entender que isso deixa de ser
local-only. O assistente não substitui análise humana.

## 6. Logs e auditoria

- Logs em `data/logs/`, rotativos.
- O CLI envia logs para stdout (D009) para não quebrar o Agendador do Windows.
- Não registrar valores de linha, nomes ou matrículas.
- A auditoria do ETL fica no SQLite (`etl_runs`, `etl_competencia`), não em
  log de texto.
- Ações humanas em investigações geram histórico (`investigacao_historico`).

## 7. Backups e restauração

- `data/backups/` fora do Git.
- `scripts/backup.ps1` usa o backup online do SQLite (WAL consistente) e copia
  `metadata/`, `parquet/_meta/`, `reports/` e `documents/`; `raw/` é opcional.
- `scripts/restore.ps1` valida manifesto/hashes e `PRAGMA integrity_check` e
  grava em `data/restore_<timestamp>`; nunca sobrescreve a base viva.
- `scripts/gc_builds.ps1` remove builds/staging antigos preservando o run
  publicado e o SHA vigente; `data/parquet/_meta/` nunca é tocado.
- Ver `docs/OPERATIONS.md` §5 para o procedimento completo.

## 8. Dependências e rede

- Rede a partir do código: apenas domínios oficiais da fonte
  (`jeap.rio.rj.gov.br`, `contrachequedoc.rio.gov.br`) e a fonte oficial do
  IPCA (SIDRA/IBGE).
- Nenhum dado do projeto é enviado a serviços externos.
- Credenciais não ficam no código; configuração via `RIO_*`/`.env` local.
- Dependências opcionais autorizadas: `reportlab` (PDF), `openpyxl` (XLSX).

## 9. Limitações conhecidas

- O histórico de rede do navegador local pode ver a requisição de uma porta
  detalhada, mesmo com `no-store`.
- Se o usuário copiar um dossiê para fora da máquina, a proteção deixa de ser
  técnica e passa a ser responsabilidade do usuário.
- O sistema não implementa autenticação; é de usuário único local. Não expor.
