$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Сначала выполните .\scripts\setup.ps1"
}

& $python -m uvicorn rxb.main:app --reload --app-dir src
