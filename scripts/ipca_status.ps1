# Exibe o estado local da serie do IPCA (periodo, competencias, hash).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Error "Ambiente virtual nao encontrado. Execute .\scripts\setup.ps1 primeiro."
    exit 1
}

Push-Location $root
try {
    & $python -m riotransparencia.analytics.ipca status
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
