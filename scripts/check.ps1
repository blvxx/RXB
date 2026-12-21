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
    @{ Name = "Pytest"; Args = @("-m", "pytest") },
    @{ Name = "Dependency audit"; Args = @("-m", "pip_audit") }
)

foreach ($check in $checks) {
    Write-Host "== $($check.Name) ==" -ForegroundColor Cyan
    & $python @($check.Args)
    if ($LASTEXITCODE -ne 0) {
        throw "Проверка '$($check.Name)' завершилась с ошибкой."
    }
}

Write-Host "Все локальные проверки пройдены." -ForegroundColor Green
