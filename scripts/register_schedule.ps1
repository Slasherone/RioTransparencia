<#
.SYNOPSIS
    Registra (ou remove) a atualizacao diaria no Agendador de Tarefas do Windows.

.DESCRIPTION
    Por padrao apenas MOSTRA o comando que seria executado (dry-run). Para criar
    a tarefa de verdade, use -Apply.

    A tarefa roda scripts\update_data.ps1 uma vez por dia, com o usuario atual,
    sem privilegios administrativos e sem janela visivel.

    A fonte publica/atualiza nos dias 7, 12 e 20 de cada mes; a execucao diaria
    garante que essas janelas sejam capturadas e que falhas de rede sejam
    repetidas no dia seguinte.

.NOTES
    Arquivo em ASCII puro: o Windows PowerShell 5.1 le .ps1 como ANSI.

.PARAMETER Apply
    Cria/atualiza a tarefa. Sem este parametro, so imprime o comando.

.PARAMETER Remove
    Remove a tarefa agendada.

.PARAMETER Time
    Horario local diario (padrao 09:00).

.PARAMETER TaskName
    Nome da tarefa (padrao "RioTransparencia - Atualizacao de dados").

.EXAMPLE
    .\scripts\register_schedule.ps1

.EXAMPLE
    .\scripts\register_schedule.ps1 -Apply -Time 07:30
#>
[CmdletBinding()]
param(
    [switch]$Apply,
    [switch]$Remove,
    [string]$Time = '09:00',
    [string]$TaskName = 'RioTransparencia - Atualizacao de dados'
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$script = Join-Path $PSScriptRoot 'update_data.ps1'

if (-not (Test-Path $script)) {
    throw "Script de coleta nao encontrado: $script"
}

$action = "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`""

if ($Remove) {
    if (-not $Apply) {
        Write-Host '[dry-run] Removeria a tarefa:' -ForegroundColor Cyan
        Write-Host "  $TaskName"
        Write-Host 'Use -Remove -Apply para remover de fato.'
        exit 0
    }
    $existing = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $existing) {
        Write-Host "Tarefa nao existe: $TaskName" -ForegroundColor Yellow
        exit 0
    }
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Tarefa removida: $TaskName" -ForegroundColor Green
    exit 0
}

if (-not $Apply) {
    Write-Host '[dry-run] Criaria a tarefa:' -ForegroundColor Cyan
    Write-Host "  Nome:    $TaskName"
    Write-Host "  Horario: diariamente as $Time"
    Write-Host "  Acao:    $action"
    Write-Host ''
    Write-Host 'Nada foi alterado no sistema. Rode com -Apply para criar a tarefa.'
    exit 0
}

# Criacao de tarefa agendada = mudanca no sistema; so executa com -Apply explicito.
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$taskAction = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`"" `
    -WorkingDirectory $root
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -DontStopOnIdleEnd `
    -ExecutionTimeLimit (New-TimeSpan -Hours 6)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $taskAction `
    -Trigger $trigger `
    -Settings $settings `
    -Description 'Coleta incremental e inspecao dos CSVs oficiais da folha do Rio de Janeiro.' `
    -Force | Out-Null

Write-Host "Tarefa registrada: $TaskName (diariamente as $Time)" -ForegroundColor Green
Write-Host "Verifique com: Get-ScheduledTask -TaskName '$TaskName' | Get-ScheduledTaskInfo"
