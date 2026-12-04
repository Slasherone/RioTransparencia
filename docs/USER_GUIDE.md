# USER_GUIDE.md — Guia do usuário

> Atualizado em 2026-12-04. Aplicação local; nada é enviado para a internet.

## 1. Início rápido

```powershell
.\scripts\setup.ps1        # cria .venv e instala dependências
.\scripts\run_backend.ps1  # inicia a API em http://127.0.0.1:8000
.\scripts\update_data.ps1  # catálogo + coleta + inspeção
.\scripts\run_tests.ps1    # suíte de testes
```

Abra `http://127.0.0.1:8000` no navegador. A API também expõe documentação
interativa em `/docs`.

## 2. Filtros globais

No topo da aplicação:

- **Competência**: mês de referência (`AAAAMM`) usado pelos módulos;
- **Conjunto de folha**: `folha_mensal@1` (NORMAL) ou `complementos@1`
  (não-NORMAL, proposto);
- **Área**: ativo apenas em telas que consultam `area` (Visão geral,
  Remunerações, Rankings, Supersalários).

Os filtros são persistidos em `sessionStorage` e refletidos na URL, exceto
matrícula (nunca vai para URL/storage).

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

Remunerações, Órgãos e áreas, Rankings, Distribuição, Concentração,
Composição, Supersalários, Anomalias e Teto constitucional. Todos declaram
conjunto, política de duplicidade e limitações.

### 3.3 Indivíduo

- **Perfil individual**: histórico observado de uma matrícula.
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

## 5. Exportações

- Dossiê de investigação: HTML, CSV, PDF e XLSX.
- Exportações gerais de tabelas/análises estão previstas na Fase 10 e serão
  adicionadas com o mesmo envelope de metodologia/limitações.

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
