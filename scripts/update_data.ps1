<#
.SYNOPSIS
    Coleta incremental dos CSVs oficiais e inspecao dos arquivos disponiveis.

.DESCRIPTION
    Executa, em sequencia:
      1. catalog  - rele a pagina da fonte e salva o catalogo datado (pulavel).
      2. update   - HEAD + GET condicional por competencia; baixa apenas o que e
                    novo ou mudou, com retomada via Range e versionamento.
      3. inspect  - inspecao estrutural/qualidade dos arquivos baixados, com
                    verificacao de integridade (registros vs. linhas fisicas).

    Pensado para execucao manual e para o Agendador de Tarefas do Windows
    (ver docs/OPERATIONS.md). Codigo de saida confiavel:
    0 = tudo ok; 1 = falha de coleta ou problema de integridade.

.NOTES
    Este arquivo usa apenas ASCII: o Windows PowerShell 5.1 le .ps1 como ANSI e
    trata aspas curvas (geradas por editores em UTF-8) como delimitador de string.

.PARAMETER Competencias
    Lista opcional de competencias (AAAAMM). Sem ela, todas as do catalogo sao
    verificadas de forma incremental.

.PARAMETER SkipCatalog
    Nao refaz a leitura do catalogo; usa o catalog_latest.json local.

.PARAMETER Force
    Re-baixa ignorando ETag/Last-Modified (o conteudo ainda e versionado se mudar).

.PARAMETER Attempts
    Tentativas por arquivo (padrao 8; a fonte e instavel).

.PARAMETER Concurrency
    Faixas Range simultaneas por arquivo, 1..8 (padrao 4; 1 = sequencial).
    Medicao real de 2026-11-26: 4 conexoes ~1,6x mais rapido que 1.

.PARAMETER SkipInspect
    Pula a etapa de inspecao.

.EXAMPLE
    .\scripts\update_data.ps1

.EXAMPLE
    .\scripts\update_data.ps1 -Competencias 202111,202610 -Attempts 12 -Concurrency 2
#>
[CmdletBinding()]
param(
    [string[]]$Competencias,
    [switch]$SkipCatalog,
    [switch]$Force,
    [switch]$SkipInspect,
    [int]$Attempts = 8,
    [int]$Concurrency = 4
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'

if (-not (Test-Path $python)) {
    throw "Ambiente virtual nao encontrado em $python. Execute .\scripts\setup.ps1 primeiro."
}

$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONPATH = (Join-Path $root 'src')

$stopwatch = [System.Diagnostics.Stopwatch]::StartNew()
$exitCode = 0
Push-Location $root
try {
    if (-not $SkipCatalog) {
        Write-Host '[1/3] Atualizando catalogo da fonte...' -ForegroundColor Cyan
        & $python -m riotransparencia.ingest catalog
        if ($LASTEXITCODE -ne 0) {
            Write-Host 'Falha ao atualizar o catalogo.' -ForegroundColor Red
            $exitCode = 1
        }
    }
    else {
        Write-Host '[1/3] Catalogo ignorado (-SkipCatalog).' -ForegroundColor DarkGray
    }

    Write-Host '[2/3] Coleta incremental...' -ForegroundColor Cyan
    $cliArgs = @(
        '-m', 'riotransparencia.ingest', 'update',
        '--attempts', "$Attempts",
        '--concurrency', "$Concurrency"
    )
    if ($Competencias) { $cliArgs += @('--competencias', ($Competencias -join ',')) }
    if ($Force) { $cliArgs += '--force' }
    & $python @cliArgs
    if ($LASTEXITCODE -ne 0) { $exitCode = 1 }

    if (-not $SkipInspect) {
        Write-Host '[3/3] Inspecao e verificacao de integridade...' -ForegroundColor Cyan
        & $python -m riotransparencia.ingest inspect
        if ($LASTEXITCODE -ne 0) { $exitCode = 1 }
    }
    else {
        Write-Host '[3/3] Inspecao ignorada (-SkipInspect).' -ForegroundColor DarkGray
    }
}
finally {
    Pop-Location
    $stopwatch.Stop()
}

$minutes = [math]::Round($stopwatch.Elapsed.TotalMinutes, 1)
if ($exitCode -eq 0) {
    Write-Host "Concluido em $minutes min sem falhas." -ForegroundColor Green
}
else {
    Write-Host "Concluido em $minutes min COM FALHAS - ver data/logs/app.log." -ForegroundColor Yellow
}

exit $exitCode
