#!/usr/bin/env python3
"""Печатает безопасные агрегаты локального пакета финансовой сверки WB."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from rxb.adapters.wildberries.finance import WildberriesSchemaError
from rxb.config import MAX_UPLOAD_BYTES, MAX_UPLOAD_MB
from rxb.wildberries_diagnostics import (
    build_safe_diagnostics,
    format_safe_diagnostics,
    safe_diagnostics_exit_code,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Проверяет структуру пакета WB и печатает только агрегированные статусы. "
            "Суммы, даты, валюты, идентификаторы и строки операций не выводятся."
        )
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/wildberries/rxb-package.json"),
        help="Локальный пакет RXB (по умолчанию data/wildberries/rxb-package.json).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        with args.input.open("rb") as package_file:
            content = package_file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            print(
                f"Ошибка: пакет превышает лимит RXB ({MAX_UPLOAD_MB} МБ).",
                file=sys.stderr,
            )
            return 2

        payload = json.loads(content.decode("utf-8-sig"))
        summary = build_safe_diagnostics(payload)
    except OSError:
        print("Ошибка: не удалось прочитать указанный файл.", file=sys.stderr)
        return 2
    except (UnicodeDecodeError, json.JSONDecodeError):
        print("Ошибка: файл не является корректным UTF-8 JSON.", file=sys.stderr)
        return 2
    except WildberriesSchemaError:
        print(
            "Ошибка: файл не соответствует ожидаемому формату полного пакета RXB.",
            file=sys.stderr,
        )
        return 2

    print(format_safe_diagnostics(summary))
    return safe_diagnostics_exit_code(summary)


if __name__ == "__main__":
    raise SystemExit(main())
