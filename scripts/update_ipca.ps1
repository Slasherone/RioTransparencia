# Atualiza a serie oficial do IPCA usada na correcao monetaria opcional.
# Fonte: IBGE/SIDRA tabela 1737, variavel 2266. Nenhum dado da folha e enviado.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Error "Ambiente virtual nao encontrado. Execute .\scripts\setup.ps1 primeiro."
    exit 1
}

Push-Location $root
try {
    & $python -m riotransparencia.analytics.ipca atualizar
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
