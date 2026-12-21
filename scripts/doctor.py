"""Проверка базовой готовности рабочего окружения."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_MODULES = ("fastapi", "uvicorn", "openpyxl", "pytest", "ruff", "pip_audit")


def main() -> int:
    print("RXB environment check")
    print(f"Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        print("ERROR: требуется Python 3.11 или новее.")
        return 1

    missing = [name for name in REQUIRED_MODULES if importlib.util.find_spec(name) is None]
    if missing:
        print("ERROR: отсутствуют модули: " + ", ".join(missing))
        print('Выполните: python -m pip install -e ".[dev]"')
        return 1

    expected_paths = ("src/rxb/main.py", "web/index.html", "tests")
    absent = [path for path in expected_paths if not (ROOT / path).exists()]
    if absent:
        print("ERROR: не найдены файлы: " + ", ".join(absent))
        return 1

    print("OK: Python, зависимости и структура проекта готовы.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
