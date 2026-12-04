# Restaura um backup em um diretorio novo (nunca sobrescreve a base viva).
# Uso:
#   .\scripts\restore.ps1 -Backup C:\caminho\backup
#   .\scripts\restore.ps1 -Backup C:\caminho\backup -Destino .\data\restore_manual
param(
  [Parameter(Mandatory = $true)][string]$Backup,
  [string]$Destino = ""
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  Write-Host "Ambiente virtual ausente. Execute .\scripts\setup.ps1 primeiro."
  exit 1
}

$argsList = @("restaurar", $Backup)
if ($Destino) { $argsList += @("--destino", $Destino) }

Push-Location $root
try {
  & $python -m riotransparencia.ops.backup @argsList
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
