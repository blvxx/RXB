from decimal import Decimal

import pytest

from rxb.analyzer import ReportSchemaError, analyze_report, parse_amount
from rxb.parsing import ParsedReport


def make_report() -> ParsedReport:
    return ParsedReport(
        headers=("Дата", "Тип операции", "Описание", "Сумма", "Номер заказа"),
        rows=[
            ("2026-12-01", "Продажа", "Продажа товара", "12000,00", "A-1"),
            ("2026-12-02", "Штраф", "Штраф за упаковку", "-500,00", "A-2"),
            ("2026-12-03", "Логистика", "Доставка", "-650,00", "A-3"),
            ("2026-12-04", "Логистика", "Доставка", "-6000,00", "A-4"),
            ("2026-12-05", "Логистика", "Повторяемая операция", "-900,00", "A-5"),
            ("2026-12-05", "Логистика", "Повторяемая операция", "-900,00", "A-5"),
        ],
        row_numbers=[2, 3, 4, 5, 6, 7],
    )


def test_analyzer_flags_only_rows_matching_rules() -> None:
    result = analyze_report(make_report())

    assert result["rows_total"] == 6
    assert result["candidate_rows"] == 3
    assert result["items"][0]["row_number"] == 3
    assert "suspicious_keyword" in result["items"][0]["flags"]
    assert result["items"][1]["row_number"] == 5
    assert "large_amount" in result["items"][1]["flags"]
    assert result["items"][2]["row_number"] == 7
    assert "possible_duplicate" in result["items"][2]["flags"]


def test_large_amount_threshold_is_inclusive() -> None:
    report = ParsedReport(
        headers=("Описание", "Сумма"),
        rows=[("Плата за услугу", "-5000")],
        row_numbers=[2],
    )

    result = analyze_report(report, threshold=Decimal("5000"))

    assert result["candidate_rows"] == 1
    assert "large_amount" in result["items"][0]["flags"]


def test_missing_amount_column_raises_helpful_error() -> None:
    report = ParsedReport(
        headers=("Описание", "Дата"),
        rows=[("Операция", "2026-12-01")],
        row_numbers=[2],
    )

    with pytest.raises(ReportSchemaError, match="Не найдена колонка"):
        analyze_report(report)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1 234,56 ₽", Decimal("1234.56")),
        ("1.234,56", Decimal("1234.56")),
        ("1,234.56", Decimal("1234.56")),
        ("(750,50)", Decimal("-750.50")),
        ("−100", Decimal("-100")),
        ("", None),
        ("не число", None),
    ],
)
def test_parse_amount(raw: str, expected: Decimal | None) -> None:
    assert parse_amount(raw) == expected
