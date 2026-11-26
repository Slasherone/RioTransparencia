# AGENTS.md — Regras para agentes no repositório Rio Transparência

Fonte da verdade funcional e técnica: `instrucoes_projeto.md`. Este arquivo resume as regras
obrigatórias de execução multiagente. Em conflito, prevalecem segurança, privacidade e
integridade dos dados; em seguida, a especificação do produto.

## Princípios inegociáveis

1. **Privacidade** — linhas da folha (nomes, matrículas, valores por pessoa, contracheques,
   identificadores ou qualquer combinação reidentificável) são dados pessoais. Nunca incluir
   em prompts, relatórios para outros agentes, web search ou serviços externos. Compartilhar
   apenas metadados agregados e não identificáveis (nomes de colunas, contagens, taxas de
   nulo). Todo processamento é local.
2. **Integridade** — arquivos em `data/raw/` são imutáveis. Nunca alterar um CSV oficial.
   Não inventar dados, fontes, campos ou resultados. Não descartar informações sem
   justificativa documentada.
3. **Evidência** — não declarar teste, funcionalidade ou etapa como concluída sem execução
   real. Todo relatório deve citar os comandos executados e seus resultados.
4. **Separação conceitual** — pessoa ≠ vínculo ≠ pagamento ≠ registro ≠ rubrica. Fato oficial
   ≠ dado tratado ≠ indicador ≠ anomalia ≠ alerta ≠ hipótese ≠ conclusão. Valor elevado ou
   outlier não prova irregularidade.
5. **Escopo** — cada agente edita apenas os arquivos do seu escopo atribuído. Havendo
   sobreposição, serializar o trabalho; nunca editar o mesmo arquivo em paralelo.

## Estrutura do repositório

| Caminho | Conteúdo |
| --- | --- |
| `src/riotransparencia/` | Código Python: `core` (config/logging), `ingest` (coleta), `etl`, `analytics`, `db` (SQLite operacional), `api` (FastAPI) |
| `web/` | Frontend estático servido pelo FastAPI |
| `tests/` | Testes automatizados (pytest) |
| `scripts/` | Automação Windows (PowerShell) |
| `docs/` | Documentação técnica e `DECISION_LOG.md` |
| `data/` | Dados locais (brutos, tratados, Parquet, metadados, logs, backups) — **ignorado pelo Git** |

## Comandos

```powershell
.\scripts\setup.ps1        # cria .venv e instala dependências
.\scripts\run_backend.ps1  # sobe a API em 127.0.0.1:8000
.\scripts\run_tests.ps1    # executa o pytest
```

## Convenções

- Identificadores de código em inglês; documentação, comentários e mensagens de commit em português.
- Commits lógicos e descritivos. `git push` **somente com autorização explícita do usuário** — nunca
  automático. O que é publicado é código e documentação; `data/` é ignorado e **jamais** vai para o
  remoto (dados pessoais não são versionados nem retransmitidos). O repositório remoto é público:
  trate tudo o que for commitado como leitura externa.
- Decisões técnicas relevantes → `docs/DECISION_LOG.md`. Progresso → `PROJECT_STATUS.md`.
- Configuração via `pydantic-settings` com prefixo `RIO_` (ex.: `RIO_DATA_DIR`). Nenhuma credencial no código.
- Testes usam dados sintéticos sempre que possível; dados reais apenas localmente e nunca em prompts.
- Rede a partir do código: somente os domínios oficiais da fonte
  (`jeap.rio.rj.gov.br`, `contrachequedoc.rio.gov.br`) e, para o IPCA, a fonte oficial definida
  na Fase correspondente. Nenhum dado do projeto é enviado a serviços externos.
