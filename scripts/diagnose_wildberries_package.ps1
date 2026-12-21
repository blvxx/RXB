param(
    [string]$InputFile = "data/wildberries/rxb-package.json"
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Сначала выполните .\scripts\setup.ps1"
}

& $python "scripts/diagnose_wildberries_package.py" --input $InputFile
exit $LASTEXITCODE
