# OPERATIONS.md — Operação local do Rio Transparência

Procedimentos de coleta, atualização, agendamento, backup e diagnóstico.
Todos os comandos rodam na raiz do repositório.

## 1. Pré-requisitos

```powershell
.\scripts\setup.ps1        # cria .venv e instala dependências
```

Os dados ficam em `data/` (fora do Git): `raw/`, `processed/`, `parquet/`,
`metadata/`, `logs/`, `backups/`, `reports/`. O caminho-base pode ser trocado com
`RIO_DATA_DIR`.

## 2. Coleta manual

```powershell
.\scripts\update_data.ps1                              # catálogo + incremental + inspeção
.\scripts\update_data.ps1 -Competencias 202111,202610  # só competências específicas
.\scripts\update_data.ps1 -SkipCatalog                 # usa catalog_latest.json local
.\scripts\update_data.ps1 -Force                       # rebaixa ignorando ETag/Last-Modified
```

O script chama o CLI em `python -m riotransparencia.ingest` e retorna **código de
saída confiável** (0 = ok, 1 = falha), adequado ao Agendador de Tarefas.

### Comandos diretos

```powershell
.\.venv\Scripts\python.exe -m riotransparencia.ingest catalog
.\.venv\Scripts\python.exe -m riotransparencia.ingest update --attempts 12
.\.venv\Scripts\python.exe -m riotransparencia.ingest inspect --compare
```

### Backfill fora da janela publicada

A página lista 60 competências, mas o repositório ainda serve URLs diretas mais
antigas (verificado em 2026-11-26: 202101–202110 → 200; 202001 → 404). Para
coletar uma competência fora do catálogo, acrescente-a ao payload do catálogo
com a origem marcada antes de rodar `update`; o downloader valida o domínio e
registra a URL — mas **não** inventa entradas. Enquanto esse suporte dedicado não
existe, use `--competencias` com um `catalog_latest.json` editado localmente,
registrando a decisão em `DECISION_LOG.md`.

## 3. Agendamento (Agendador de Tarefas do Windows)

```powershell
.\scripts\register_schedule.ps1                      # dry-run: só mostra o comando
.\scripts\register_schedule.ps1 -Apply -Time 07:30   # cria a tarefa diária
.\scripts\register_schedule.ps1 -Remove -Apply       # remove
```

- A tarefa roda com o usuário atual, sem privilégios administrativos, janela
  oculta e limite de 6 h.
- Frequência diária: cobre os dias 7/12/20 em que a fonte atualiza, e repete
  automaticamente qualquer falha de rede no dia seguinte.
- Instalar a tarefa **altera o sistema** — por isso o script só age com `-Apply`.

## 4. O que observar depois de uma coleta

| Local | Conteúdo |
| --- | --- |
| `data/metadata/catalog_latest.json` | catálogo vigente (URLs, competências, nomes) |
| `data/metadata/catalog_<ts>.json` | histórico imutável de cada leitura do catálogo |
| `data/metadata/inspection_<YYYYMM>.json` | schema/qualidade por competência |
| `data/metadata/inspection_compare_<A>_vs_<B>.json` | comparação estrutural |
| `data/raw/<ano>/<mês>/` | CSV vigente |
| `data/raw/<ano>/<mês>/versions/` | versões anteriores preservadas |
| `data/operacional.sqlite3` | `files` (estado atual) e `download_history` (tentativas) |
| `data/logs/app.log` | log rotativo (2 MB × 5) |

Sinais de problema:

- `status='failed'` em `files` ou `error` preenchido em `download_history`;
- `integrity_ok=false` ou `truncate_ragged_lines_used=true` na inspeção;
- `structure.ragged=true` (linhas com número de campos diferente);
- `rows != rows_expected` na inspeção;
- aviso de SHA-256 divergente entre disco e banco.

## 5. Backup e restauração

Backup (copiar, nunca mover):

```powershell
$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
Copy-Item data\operacional.sqlite3 "data\backups\operacional_$stamp.sqlite3"
```

- Os CSVs em `data/raw/` são imutáveis e versionados; para preservá-los,
  copie a pasta (ou só `versions/`) para outro volume.
- Restauração: pare o backend, substitua `data/operacional.sqlite3` pela cópia e
  reinicie. Os `files` podem ser reconstruídos com `catalog` + `update`
  (os arquivos em `raw/` não são apagados por isso).
- Nunca edite um CSV em `data/raw/`: a integridade é verificada por SHA-256.

## 6. Diagnóstico rápido

```powershell
# o que está registrado no banco operacional
.\.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('data/operacional.sqlite3');print(c.execute('select competencia,status,size_bytes,collected_at from files order by competencia').fetchall())"

# tail do log
Get-Content data\logs\app.log -Tail 50

# suíte de testes
.\scripts\run_tests.ps1
```

## 7. Privacidade operacional

- Os CSVs contêm nomes, matrículas e valores: são dados pessoais.
- Nada de `data/` vai para o Git, para a nuvem ou para serviços externos.
- Logs e relatórios de inspeção guardam apenas agregados (contagens, taxas,
  hashes, nomes de colunas). Não registre linhas em log, issue ou chat.
