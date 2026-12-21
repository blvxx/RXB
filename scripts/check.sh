#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -x ".venv/bin/python" ]]; then
  echo "Сначала выполните: bash scripts/setup.sh" >&2
  exit 1
fi

.venv/bin/python scripts/doctor.py
.venv/bin/python -m ruff check src tests
.venv/bin/python -m ruff format --check src tests
.venv/bin/python -m pytest
.venv/bin/pip-audit --skip-editable
echo "Все локальные проверки пройдены."
