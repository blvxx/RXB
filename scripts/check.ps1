$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    throw "Сначала выполните .\scripts\setup.ps1"
}

$checks = @(
    @{ Name = "Environment"; Args = @("scripts/doctor.py") },
    @{ Name = "Ruff lint"; Args = @("-m", "ruff", "check", "src", "tests") },
    @{ Name = "Ruff format"; Args = @("-m", "ruff", "format", "--check", "src", "tests") },
    @{ Name = "Pytest"; Args = @("-m", "pytest") }
)

foreach ($check in $checks) {
    Write-Host "== $($check.Name) ==" -ForegroundColor Cyan
    $commandArgs = $check.Args
    & $python @commandArgs
    if ($LASTEXITCODE -ne 0) {
        throw "Проверка '$($check.Name)' завершилась с ошибкой."
    }
}

Write-Host "== Dependency audit ==" -ForegroundColor Cyan
& (Join-Path (Get-Location) ".venv\Scripts\pip-audit.exe") --skip-editable
if ($LASTEXITCODE -ne 0) {
    throw "Проверка уязвимостей зависимостей завершилась с ошибкой."
}

Write-Host "Все локальные проверки пройдены." -ForegroundColor Green
