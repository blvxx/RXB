#!/usr/bin/env python3
"""Локальная выгрузка полной сверки WB в безопасный пакет RXB."""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from datetime import date
from pathlib import Path
from typing import Any

from rxb.adapters.wildberries.client import WildberriesAPIError, WildberriesFinanceClient
from rxb.config import MAX_UPLOAD_BYTES, MAX_UPLOAD_MB
from rxb.adapters.wildberries.package import (
    WildberriesPackageError,
    build_reconciliation_package,
)


def _date_argument(value: str) -> str:
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("Нужен формат YYYY-MM-DD.") from exc
    return value


def _progress(label: str, page: int, status: int, rows: int) -> None:
    if status == 204:
        print(f"{label}: получен HTTP 204 — страницы закончились.")
    else:
        print(f"{label}: страница {page}, HTTP {status}, записей: {rows}.")


def _wait_notice(seconds: float) -> None:
    print(f"Лимит WB API: пауза {seconds:.0f} сек. перед следующим запросом.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Получает список финансовых отчётов WB и их детализацию, "
            "затем сохраняет очищенный пакет для локального RXB."
        )
    )
    parser.add_argument("--date-from", required=True, type=_date_argument)
    parser.add_argument("--date-to", required=True, type=_date_argument)
    parser.add_argument("--period", choices=("weekly", "daily"), default="weekly")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/wildberries/rxb-package.json"),
        help="Куда сохранить безопасный JSON-пакет.",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if date.fromisoformat(args.date_from) > date.fromisoformat(args.date_to):
        parser.error("--date-from не может быть позже --date-to.")

    token = os.environ.get("WB_FINANCE_TOKEN", "").strip()
    if not token:
        token = getpass.getpass("Токен WB категории «Финансы» (ввод скрыт): ").strip()
    if not token:
        parser.error("Токен не задан. Файлы не создавались.")

    client = WildberriesFinanceClient(
        token,
        min_interval_seconds=65,
        on_wait=_wait_notice,
        on_page=_progress,
    )
    # Удаляем локальную ссылку на секрет до обработки результатов.
    del token

    try:
        print("Получаю список отчётов WB…")
        reports, reports_status, reports_pages = client.fetch_reports(
            args.date_from,
            args.date_to,
            args.period,
        )
        if not reports:
            raise WildberriesAPIError(
                "WB не вернул отчётов за этот период. Проверьте даты и период отчётов."
            )

        print(f"Найдено отчётов: {len(reports)}. Получаю детализацию…")
        details, details_status, details_pages = client.fetch_details(
            args.date_from,
            args.date_to,
            args.period,
        )
        package: dict[str, Any] = build_reconciliation_package(
            [reports],
            [details],
            date_from=args.date_from,
            date_to=args.date_to,
            period=args.period,
            reports_final_http_status=reports_status,
            details_final_http_status=details_status,
        )
        package["export"]["reports_pages_received"] = reports_pages
        package["export"]["details_pages_received"] = details_pages

        output_path: Path = args.output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_name(output_path.name + ".tmp")
        serialized = json.dumps(package, ensure_ascii=False, indent=2) + "\n"
        if len(serialized.encode("utf-8")) > MAX_UPLOAD_BYTES:
            raise WildberriesPackageError(
                f"Пакет больше лимита RXB {MAX_UPLOAD_MB} МБ. "
                "Разделите диапазон на меньшие интервалы."
            )
        temporary_path.write_text(serialized, encoding="utf-8")
        temporary_path.replace(output_path)

        print()
        print("Выгрузка завершена.")
        print(f"Сводных отчётов: {len(package['reports'])}")
        print(f"Строк детализации: {len(package['details'])}")
        print("Оба цикла пагинации завершились фактическим HTTP 204.")
        print(f"Файл пакета: {output_path.resolve()}")
        print("Токен не записывался в файл. В пакет включены только разрешённые поля.")
        print("Загрузи этот JSON в локальное приложение RXB.")
        return 0
    except (WildberriesAPIError, WildberriesPackageError, OSError, ValueError) as exc:
        print(f"Ошибка выгрузки: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
