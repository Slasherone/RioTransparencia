# Inicia a API local do Rio Transparencia em 127.0.0.1:8000.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
& (Join-Path $root ".venv\Scripts\python.exe") -m uvicorn riotransparencia.api.main:app --host 127.0.0.1 --port 8000 --no-access-log
