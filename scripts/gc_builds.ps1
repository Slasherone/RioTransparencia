# Coleta de lixo de builds/staging. Padrao: dry-run.
# Uso:
#   .\scripts\gc_builds.ps1
#   .\scripts\gc_builds.ps1 -ManterBuilds 1 -ManterStaging 1 -Aplicar
param(
  [int]$ManterBuilds = 2,
  [int]$ManterStaging = 2,
  [switch]$Aplicar
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
  Write-Host "Ambiente virtual ausente. Execute .\scripts\setup.ps1 primeiro."
  exit 1
}

$argsList = @("--manter-builds", "$ManterBuilds", "--manter-staging", "$ManterStaging")
if ($Aplicar) { $argsList += "--aplicar" }

Push-Location $root
try {
  & $python -m riotransparencia.ops.gc @argsList
  exit $LASTEXITCODE
} finally {
  Pop-Location
}
