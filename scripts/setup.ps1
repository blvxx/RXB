$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 -m venv .venv
    } else {
        & python -m venv .venv
    }
    if ($LASTEXITCODE -ne 0) { throw "Не удалось создать виртуальное окружение." }
}

$python = Join-Path (Get-Location) ".venv\Scripts\python.exe"
& $python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "Не удалось обновить pip." }

& $python -m pip install -e ".[dev]"
if ($LASTEXITCODE -ne 0) { throw "Не удалось установить зависимости RXB." }

& $python scripts/doctor.py
if ($LASTEXITCODE -ne 0) { throw "Проверка окружения не пройдена." }

Write-Host ""
Write-Host "Готово. Запустите: .\scripts\dev.ps1" -ForegroundColor Green
