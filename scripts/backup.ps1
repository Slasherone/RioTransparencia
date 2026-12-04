# Cria um backup local do estado operacional do Rio Transparencia.
# Uso:
#   .\scripts\backup.ps1
#   .\scripts\backup.ps1 -Destino C:\caminho\backup -IncluirRaw
param(
  [string]$Destino = "",
  [switch]$IncluirRaw
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  Write-Host "Ambiente virtual ausente. Execute .\scripts\setup.ps1 primeiro."
  exit 1
}

$argsList = @("criar")
if ($Destino) { $argsList += @("--destino", $Destino) }
if ($IncluirRaw) { $argsList += "--incluir-raw" }

Push-Location $root
try {
  & $python -m riotransparencia.ops.backup @argsList
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
