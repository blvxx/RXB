param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9]{4}-[0-9]{2}-[0-9]{2}$')]
    [string]$DateFrom,

    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[0-9]{4}-[0-9]{2}-[0-9]{2}$')]
    [string]$DateTo,

    [ValidateSet("weekly", "daily")]
    [string]$Period = "weekly",

    [string]$Output = "data/wildberries/rxb-package.json"
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Сначала выполните .\scripts\setup.ps1"
}

$commandArgs = @(
    "scripts/fetch_wildberries_reconciliation.py"
    "--date-from"
    $DateFrom
    "--date-to"
    $DateTo
    "--period"
    $Period
    "--output"
    $Output
)

& $python @commandArgs
if ($LASTEXITCODE -ne 0) {
    throw "Выгрузка WB завершилась с ошибкой. Пакет не готов к загрузке в RXB."
}
