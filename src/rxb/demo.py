"""Синтетические наборы данных для демонстрации RXB."""

from decimal import Decimal

from rxb.adapters.wildberries.demo_data import WB_DEMO_RECORDS
from rxb.adapters.wildberries.finance import analyze_wildberries_payload
from rxb.analyzer import analyze_report
from rxb.parsing import ParsedReport

DEMO_HEADERS = (
    "Дата",
    "Тип операции",
    "Описание",
    "Сумма",
    "Номер заказа",
)

DEMO_ROWS = [
    ("2026-12-01", "Продажа", "Продажа товара", "24500,00", "ORD-1001"),
    ("2026-12-01", "Логистика", "Доставка покупателю", "-650,00", "ORD-1001"),
    ("2026-12-02", "Штраф", "Штраф за нарушение упаковки", "-5200,00", "ORD-1002"),
    ("2026-12-03", "Корректировка", "Корректировка взаиморасчётов", "-1150,00", "ORD-1003"),
    ("2026-12-03", "Хранение", "Хранение на складе", "-320,00", "ORD-1004"),
    ("2026-12-04", "Удержание", "Удержание за повреждение товара", "-7200,00", "ORD-1005"),
    ("2026-12-05", "Продажа", "Продажа товара", "13200,00", "ORD-1006"),
    ("2026-12-06", "Логистика", "Доставка покупателю", "-900,00", "ORD-1007"),
    ("2026-12-06", "Логистика", "Доставка покупателю", "-900,00", "ORD-1007"),
]


def build_demo_report() -> dict:
    report = ParsedReport(
        headers=DEMO_HEADERS,
        rows=[tuple(row) for row in DEMO_ROWS],
        row_numbers=list(range(2, len(DEMO_ROWS) + 2)),
        sheet_name="Синтетический пример",
    )
    result = analyze_report(report, threshold=Decimal("5000"))
    result["source"] = {
        "filename": "synthetic-demo.csv",
        "sheet": "Синтетический пример",
    }
    result["demo"] = True
    result["notice"] = (
        "Это синтетический пример в рублях, а не реальная выгрузка Wildberries или Ozon. "
        + result["notice"]
    )
    return result


def build_wildberries_demo_report() -> dict:
    result = analyze_wildberries_payload(WB_DEMO_RECORDS)
    result["source"] = {
        "filename": "wildberries-finance-demo.json",
        "sheet": None,
    }
    result["demo"] = True
    result["notice"] = (
        "Это искусственный пример структуры WB API, не данные реального продавца. "
        + result["notice"]
    )
    return result
