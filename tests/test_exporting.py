from io import BytesIO

from openpyxl import load_workbook

from rxb.exporting import build_xlsx_report


def _sample_report() -> dict:
    return {
        "source": {"filename": "seller-report.csv"},
        "rules_version": "0.1.0",
        "rows_total": 12,
        "candidate_rows": 1,
        "candidate_amount_total": 1250.5,
        "candidate_amount_totals_by_currency": {"RUB": 1250.5},
        "notice": "Строки требуют ручной проверки.",
        "items": [
            {
                "row_number": 8,
                "date": "2026-12-01",
                "description": "Штраф за упаковку",
                "reference": "ORDER-8",
                "amount": 1250.5,
                "currency": "RUB",
                "severity": "high",
                "flags": ["suspicious_keyword"],
                "reasons": ["Сверьте начисление с первичным документом."],
            }
        ],
        "integrity": {
            "status": "incomplete",
            "requested_date_from": "2026-11-30",
            "requested_date_to": "2026-12-06",
            "reports_in_summary": 1,
            "details_rows_received": 3,
            "issues": ["Не подтверждён финальный HTTP 204."],
            "warnings": ["Есть повторяющиеся строки."],
        },
        "reconciliation": {
            "status": "mismatch",
            "reports": [
                {
                    "report_id": "700001",
                    "currency": "RUB",
                    "date_from": "2026-11-30",
                    "date_to": "2026-12-06",
                    "rows_count": 3,
                    "quantity_two_rows_count": 1,
                    "checks": [
                        {
                            "field": "penaltySum",
                            "actual": 10.0,
                            "expected": 8.0,
                            "difference": 2.0,
                            "status": "mismatch",
                            "message": "Суммы отличаются.",
                        }
                    ],
                }
            ],
        },
    }


def test_xlsx_export_contains_summary_candidates_and_reconciliation() -> None:
    workbook_bytes = build_xlsx_report(_sample_report())
    workbook = load_workbook(BytesIO(workbook_bytes), data_only=False)

    assert workbook.sheetnames == ["Итоги", "Строки для проверки", "Сверка WB"]
    summary = workbook["Итоги"]
    assert summary["A3"].value == "Исходный файл"
    assert summary["B3"].value == "seller-report.csv"
    assert summary["A4"].value == "Версия правил RXB"
    assert summary["A7"].value == "Кандидатов на ручную проверку"
    assert summary["B7"].value == 1

    candidates = workbook["Строки для проверки"]
    assert candidates["A2"].value == "8"
    assert candidates["C2"].value == "Штраф за упаковку"
    assert candidates["E2"].value == 1250.5
    assert candidates["F2"].value == "RUB"
    assert candidates["G2"].value == "Высокий"
    assert candidates.max_row == 2

    reconciliation = workbook["Сверка WB"]
    assert reconciliation["A2"].value == "700001"
    assert reconciliation["F2"].value == "penaltySum"
    assert reconciliation["G2"].value == 10
    assert reconciliation["H2"].value == 8
    assert reconciliation["I2"].value == 2
    assert reconciliation["J2"].value == "Расхождение"


def test_xlsx_export_writes_untrusted_text_as_text_not_excel_formula() -> None:
    report = _sample_report()
    formula_like = '=HYPERLINK("https://example.invalid","open")'
    report["source"]["filename"] = formula_like
    report["items"][0]["description"] = formula_like

    workbook = load_workbook(BytesIO(build_xlsx_report(report)), data_only=False)
    summary = workbook["Итоги"]
    candidates = workbook["Строки для проверки"]

    assert summary["B3"].value == formula_like
    assert summary["B3"].data_type == "s"
    assert candidates["C2"].value == formula_like
    assert candidates["C2"].data_type == "s"


def test_xlsx_export_handles_empty_candidate_list() -> None:
    report = _sample_report()
    report["items"] = []
    report["candidate_rows"] = 0

    workbook = load_workbook(BytesIO(build_xlsx_report(report)))
    candidates = workbook["Строки для проверки"]

    assert candidates["A2"].value == "Совпадений с текущими правилами нет."
    assert len(candidates.tables) == 0
