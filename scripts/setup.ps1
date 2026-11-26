# Configura o ambiente virtual e instala as dependencias do projeto.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Criando ambiente virtual em $root\.venv ..."
    python -m venv (Join-Path $root ".venv")
}

& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install -e ("{0}[dev]" -f $root)
& $venvPython -c "import fastapi, uvicorn, pydantic, polars, duckdb, requests; print('Dependencias OK')"
Write-Host "Ambiente pronto. Use .\scripts\run_backend.ps1 para iniciar a API."
