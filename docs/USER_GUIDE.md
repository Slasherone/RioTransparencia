# USER_GUIDE.md — Guia do usuário

> Atualizado em 2026-12-17. Aplicação local; nada é enviado para a internet.

## 1. Início rápido

```powershell
.\scripts\setup.ps1        # cria .venv e instala dependências
.\scripts\run_backend.ps1  # inicia a API em http://127.0.0.1:8000
.\scripts\update_data.ps1  # catálogo + coleta + inspeção
.\scripts\run_tests.ps1    # suíte de testes
```

Abra `http://127.0.0.1:8000` no navegador. A API também expõe documentação
interativa em `/docs`.

## 2. Navegação, filtros e preferências visuais

A aplicação abre em **Análise → Rankings**. A Sidebar e a barra de **Filtros
globais** podem ser recolhidas pelos botões de seta no topo, liberando espaço
na tela. Os grupos da Sidebar são expansíveis: por padrão **Análise** e
**Indivíduo** ficam abertos e os demais recolhidos; o grupo da rota ativa abre
automaticamente ao navegar. Em modo recolhido, a Sidebar vira um trilho de
ícones com tooltips.

As preferências visuais (sidebar/filtros recolhidos, grupos fechados e tamanho
de página do Ranking) ficam em `localStorage` na chave `rio:ui:v1`, sem nenhum
dado pessoal. Os filtros globais continuam em `sessionStorage` e na URL, exceto
matrícula (nunca vai para a URL da aplicação nem para storage; a rota detalhada
local da API ainda a recebe em query string, visível apenas no tráfego local —
D064).

No topo da aplicação:

- **Competência**: mês de referência (`AAAAMM`) usado pelos módulos;
- **Conjunto de folha**: `folha_mensal@1` (NORMAL) ou `complementos@1`
  (não-NORMAL, proposto);
- **Área**: ativo nas telas que consultam `area` (Visão geral, Remunerações,
  Rankings, Concentração e Supersalários). Em Concentração, o recorte de área
  recalcula percentis, Gini, Lorenz e a lista de registros.

## 3. Telas

### 3.1 Panorama da base

- **Visão geral**: KPIs da base, cobertura, qualidade resumida.
- **Competências**: lista, detalhe da inspeção e histórico de coleta.
- **Atualizações**: tentativas de coleta (somente leitura).
- **Qualidade**: integridade, completude, unicidade, consistência, atualidade,
  estabilidade de schema, cobertura histórica; visão por coluna.
- **Auditoria ETL**: runs, competências, duração, falhas e conferência entre o
  ponteiro publicado e o SQLite.

### 3.2 Análise

A Sidebar agrupa as telas em hubs com abas internas (as rotas antigas continuam
válidas):

- **Rankings** (entrada principal): todos os registros da competência, com
  paginação no servidor (tamanho de página 25/50/100/200/500), ordenação por
  valor bruto, valor líquido, nome, unidade ou tipo de folha (maior/menor ou
  A–Z/Z–A; padrão: maior bruto). Clique em uma linha ou cartão para abrir o
  **Perfil individual**.
- **Remunerações e distribuição**: Remunerações, Distribuição, Concentração e
  Composição.
  - Em **Concentração**, os cartões de 1%/5%/10% têm o botão “Ver registros”:
    abre a lista paginada de quem compõe o recorte, com o limiar (p99/p95/p90),
    ordenação e clique para o Perfil. Empates no limiar entram inteiros.
- **Remuneração elevada**: Supersalários, Anomalias e Teto constitucional.
  - Em **Supersalários**, cada faixa tem “Ver registros”, com filtros por
    faixa e tipo de folha, ordenação, paginação e busca local por nome,
    matrícula ou unidade. A busca viaja no corpo da requisição local (POST),
    não na URL, e não é gravada em storage/logs.
  - Em **Anomalias**, os registros marcados são paginados além do limite
    anterior, com ordenação (padrão por desvio) e clique para o Perfil.
- **Órgãos e áreas**: entrada própria.

Todos declaram conjunto, política de duplicidade e limitações. Os hubs e
abas estão disponíveis também em Panorama da base (Base e qualidade),
Investigação (Monitoramento e Central) e Referência (Documentação e dados).

### 3.3 Indivíduo

- **Perfil individual**: histórico observado de uma matrícula, com nome
  observado mais recente e lista de nomes observados na janela quando variam.
  Pode ser aberto por busca manual ou clique em uma linha das listas
  detalhadas; nesse caso a matrícula fica apenas em memória (nunca na URL,
  storage ou logs) e o formulário é recarregado automaticamente.
- **Comparações**: posição frente a grupo de referência, com supressão por
  `k` (grupos pequenos).

### 3.4 Investigação

- **Investigações**: criação, edição, comentários, evidências referenciadas,
  documentos e dossiê (HTML/CSV/PDF/XLSX).
- **Monitoramento**: fonte, institucional, favoritos, regras e alertas.
- **Central de Inteligência**: achados agregados com confiança, limitações,
  hipóteses e ação "criar investigação".

### 3.5 Referência

- **Metodologia**: visão narrativa dos métodos.
- **Indicadores**: registro versionado com fórmula, conjunto, política de
  duplicidade, IPCA e limitações. Clique em uma linha para ver o detalhe.
- **Dicionário de dados**: campos da fonte, staging, fato e semântico, com
  tipo, origem e limitações.
- **Linhagem**: cadeia de uma competência (fonte → bruto → inspeção →
  staging → build → publicação → SQLite).

## 4. Leitura responsável

- Valor alto, outlier ou possível extrapolação de teto **não** são
  irregularidade.
- Integridade de arquivo não é qualidade semântica.
- Duplicidades são preservadas; a política de cada indicador é declarada.
- Comparações e linha do tempo são observacionais: a fonte não tem cargo,
  função ou situação funcional.
- Ausência de registro não é desligamento.

## 5. Rio Copilot (opcional)

A tela `#/copilot` permite configurar um endpoint local compatível com OpenAI
(Ollama, LM Studio etc.) e conversar sobre agregados.

1. **Desligado por padrão.** A aplicação funciona normalmente sem ele.
2. **Configuração:** URL base, modelo, chave opcional, timeout, temperatura,
   tokens e iterações. O padrão é `http://127.0.0.1:11434/v1` (Ollama).
3. **Privacidade:** apenas endpoints locais são aceitos por padrão; para usar
   um endpoint remoto é preciso marcar a opção explícita, com aviso.
4. **Ferramentas:** o modelo escolhe entre resumo, série, órgãos, anomalias,
   teto, concentração, composição, qualidade, fonte e indicadores. O backend
   calcula; o modelo só interpreta.
5. **Sem dados individuais:** nome, matrícula e valores individuais não entram
   no contexto. Se a pergunta exigir isso, o assistente deve recusar e indicar
   a tela local apropriada.
6. **Conversa:** não é persistida no navegador; o histórico enviado é limitado
   às últimas mensagens.

Se o endpoint não estiver ativo, a tela mostra o erro e não inventa resposta.

## 6. Exportações

- **Exportações gerais:** `#/exportacoes` permite baixar 12 indicadores
  agregados em CSV, Excel (XLSX) ou PDF. Todo arquivo inclui título, filtros,
  fonte, data de geração, fórmula e limitações. Ranking/perfil/comparação/
  timeline/registros individuais **não** são exportados por essa rota.
- **Dossiê de investigação:** HTML, CSV, PDF e XLSX, com evidências e
  histórico.
- A API é `POST /api/exportacoes`; o catálogo está em
  `GET /api/exportacoes/indicadores`.

## 6.1 Backup e restauração

```powershell
.\scripts\backup.ps1
.\scripts\restore.ps1 -Backup data\backups\backup_<timestamp>
.\scripts\gc_builds.ps1            # dry-run
.\scripts\gc_builds.ps1 -Aplicar   # remove builds/staging antigos
```

A restauração grava em `data/restore_<timestamp>` e valida hashes/integridade;
nunca sobrescreve a base viva. Ver `docs/OPERATIONS.md` §5.

## 6. Privacidade no uso diário

- Não compartilhe dossiês ou capturas com dados individuais fora do ambiente
  autorizado.
- O backend não grava matrícula de query string no log; ainda assim, o
  histórico de rede do navegador local pode ver a requisição.
- O Copilot (Fase 9) é opcional e local-only; quando desligado, a aplicação
  continua funcionando.

## 7. Solução de problemas

| Sintoma | Ação |
| --- | --- |
| "Sem conexão com a API local" | execute `.\scripts\run_backend.ps1` |
| tela sem dados | verifique competência/conjunto e a coleta |
| qualidade sem inspeção | rode `.\scripts\update_data.ps1` |
| linhagem com etapa ausente | confira `data/raw/`, `processed/staging/`, `parquet/` |
| ETL sem runs | execute `python -m riotransparencia.etl build` |
| `/docs` não abre | confirme `127.0.0.1:8000` e o firewall local |

## 8. Atualização e operação

Ver `docs/OPERATIONS.md` para coleta, agendamento, IPCA, backup, restauração e
diagnóstico. O agendamento é **dry-run por padrão**; só é aplicado com
autorização explícita (D054).
