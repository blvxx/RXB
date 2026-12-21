"""Формирование локального XLSX-отчёта по результатам анализа RXB."""

from __future__ import annotations

from io import BytesIO
from math import isfinite
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo


SEVERITY_LABELS = {"high": "Высокий", "medium": "Средний", "low": "Низкий"}
INTEGRITY_LABELS = {
    "complete": "Полнота подтверждена по манифесту",
    "incomplete": "Полнота не подтверждена",
    "not_verified": "Полнота не проверена",
}
RECONCILIATION_LABELS = {
    "matched": "Суммы сходятся",
    "mismatch": "Есть расхождения",
    "partial": "Сверка частичная",
    "not_ready": "Полнота не подтверждена",
    "not_checked": "Сверка не проводилась",
}
CHECK_LABELS = {
    "match": "Совпадает",
    "mismatch": "Расхождение",
    "not_checked": "Не проверено",
}


def _text(cell: Any, value: Any) -> None:
    """Записать недоверенное значение именно как текст, не как формулу Excel."""

    cell.value = "" if value is None else str(value)
    cell.data_type = "s"
    cell.alignment = Alignment(vertical="top", wrap_text=True)


def _number(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not isfinite(value):
        return None
    return value


def _style_title(sheet: Any, title: str, columns: int) -> None:
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)
    cell = sheet.cell(row=1, column=1, value=title)
    cell.fill = PatternFill("solid", fgColor="12243A")
    cell.font = Font(name="Aptos Display", size=16, bold=True, color="FFFFFF")
    cell.alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 32


def _style_headers(sheet: Any, row: int, columns: int) -> None:
    for column in range(1, columns + 1):
        cell = sheet.cell(row=row, column=column)
        cell.fill = PatternFill("solid", fgColor="1D4054")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    sheet.row_dimensions[row].height = 30


def _add_table(sheet: Any, name: str, columns: int) -> None:
    if sheet.max_row < 2:
        return
    ref = f"A1:{get_column_letter(columns)}{sheet.max_row}"
    table = Table(displayName=name, ref=ref)
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    sheet.add_table(table)


def _summary_sheet(workbook: Workbook, report: dict[str, Any]) -> None:
    sheet = workbook.active
    sheet.title = "Итоги"
    _style_title(sheet, "RXB — отчёт финансовой проверки", 4)

    source = report.get("source") or {}
    integrity = report.get("integrity") or {}
    reconciliation = report.get("reconciliation") or {}

    rows: list[tuple[str, Any]] = [
        ("Исходный файл", source.get("filename", "—")),
        ("Версия правил RXB", report.get("rules_version", "—")),
        ("Обработано строк", report.get("rows_total", 0)),
        ("Кандидатов на ручную проверку", report.get("candidate_rows", 0)),
        ("Полнота выгрузки WB", INTEGRITY_LABELS.get(integrity.get("status"), "Не применимо")),
        (
            "Сверка итогов WB",
            RECONCILIATION_LABELS.get(reconciliation.get("status"), "Не проводилась"),
        ),
    ]
    if integrity.get("requested_date_from") and integrity.get("requested_date_to"):
        rows.append(
            (
                "Период выгрузки",
                f"{integrity['requested_date_from']} — {integrity['requested_date_to']}",
            )
        )
    for key, label in (
        ("reports_in_summary", "Отчётов в сводке WB"),
        ("reports_pages_received", "Страниц списка отчётов"),
        ("details_pages_received", "Страниц детализации"),
        ("details_rows_received", "Получено строк детализации"),
        ("details_rows_unique", "Уникальных строк детализации"),
    ):
        if integrity.get(key) is not None:
            rows.append((label, integrity[key]))

    currency_totals = report.get("candidate_amount_totals_by_currency") or {}
    if currency_totals:
        rows.append(("Сумма кандидатов", "Суммы показаны отдельно по валютам"))
        for currency, amount in sorted(currency_totals.items()):
            rows.append((f"Кандидаты — {currency}", _number(amount)))
    elif report.get("candidate_amount_total") is not None:
        rows.append(("Сумма кандидатов", _number(report.get("candidate_amount_total"))))

    row_index = 3
    for label, value in rows:
        _text(sheet.cell(row=row_index, column=1), label)
        cell = sheet.cell(row=row_index, column=2)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            cell.value = value
            cell.number_format = '#,##0.00;[Red]-#,##0.00'
        else:
            _text(cell, value)
        cell.alignment = Alignment(vertical="top", wrap_text=True)
        row_index += 1

    row_index += 1
    _text(sheet.cell(row=row_index, column=1), "Важное ограничение")
    sheet.cell(row=row_index, column=1).font = Font(bold=True, color="9A5B00")
    row_index += 1
    _text(
        sheet.cell(row=row_index, column=1),
        report.get(
            "notice",
            "Отмеченные строки требуют ручной проверки и не доказывают ошибку маркетплейса.",
        ),
    )
    sheet.merge_cells(start_row=row_index, start_column=1, end_row=row_index, end_column=4)
    sheet.cell(row=row_index, column=1).fill = PatternFill("solid", fgColor="FFF2D6")
    sheet.row_dimensions[row_index].height = 48
    row_index += 2

    for title, entries in (
        ("Проблемы полноты", integrity.get("issues") or []),
        ("Предупреждения", integrity.get("warnings") or []),
    ):
        if not entries:
            continue
        _text(sheet.cell(row=row_index, column=1), title)
        sheet.cell(row=row_index, column=1).font = Font(bold=True)
        row_index += 1
        for entry in entries:
            _text(sheet.cell(row=row_index, column=1), entry)
            sheet.merge_cells(
                start_row=row_index, start_column=1, end_row=row_index, end_column=4
            )
            row_index += 1

    sheet.column_dimensions["A"].width = 38
    sheet.column_dimensions["B"].width = 42
    sheet.column_dimensions["C"].width = 18
    sheet.column_dimensions["D"].width = 18
    sheet.freeze_panes = "A3"
    sheet.sheet_view.showGridLines = False


def _candidates_sheet(workbook: Workbook, report: dict[str, Any]) -> None:
    sheet = workbook.create_sheet("Строки для проверки")
    headers = [
        "Строка источника",
        "Дата",
        "Операция",
        "Ссылка / ID",
        "Сумма",
        "Валюта",
        "Приоритет",
        "Признаки",
        "Почему отмечена",
    ]
    sheet.append(headers)
    _style_headers(sheet, 1, len(headers))

    items = report.get("items") or []
    for item in items:
        sheet.append(
            [
                None,
                None,
                None,
                None,
                _number(item.get("amount")),
                None,
                None,
                None,
                None,
            ]
        )
        row = sheet.max_row
        for column, key in (
            (1, "row_number"),
            (2, "date"),
            (3, "description"),
            (4, "reference"),
            (6, "currency"),
            (7, "severity"),
        ):
            value = item.get(key)
            if key == "severity":
                value = SEVERITY_LABELS.get(value, "Низкий")
            _text(sheet.cell(row=row, column=column), value)
        _text(sheet.cell(row=row, column=8), "; ".join(item.get("flags") or []))
        _text(sheet.cell(row=row, column=9), "\n".join(item.get("reasons") or []))
        sheet.cell(row=row, column=5).number_format = '#,##0.00;[Red]-#,##0.00'

    if not items:
        _text(sheet.cell(row=2, column=1), "Совпадений с текущими правилами нет.")
        sheet.merge_cells("A2:I2")
    else:
        _add_table(sheet, "RxbCandidates", len(headers))

    widths = [16, 16, 36, 24, 16, 12, 14, 28, 72]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.sheet_view.showGridLines = False


def _reconciliation_sheet(workbook: Workbook, report: dict[str, Any]) -> None:
    sheet = workbook.create_sheet("Сверка WB")
    headers = [
        "Отчёт",
        "Валюта",
        "Период",
        "Строк детализации",
        "Строк quantity=2",
        "Показатель",
        "По детализации",
        "В сводке",
        "Разница",
        "Статус",
        "Пояснение",
    ]
    sheet.append(headers)
    _style_headers(sheet, 1, len(headers))

    reconciliation = report.get("reconciliation") or {}
    report_entries = reconciliation.get("reports") or []
    for report_entry in report_entries:
        period = " — ".join(
            value
            for value in (report_entry.get("date_from"), report_entry.get("date_to"))
            if value
        )
        checks = report_entry.get("checks") or []
        if not checks:
            checks = [{"field": "—", "message": "Для отчёта нет результатов сверки."}]
        for check in checks:
            sheet.append(
                [
                    None,
                    None,
                    None,
                    _number(report_entry.get("rows_count")),
                    _number(report_entry.get("quantity_two_rows_count")),
                    None,
                    _number(check.get("actual")),
                    _number(check.get("expected")),
                    _number(check.get("difference")),
                    None,
                    None,
                ]
            )
            row = sheet.max_row
            for column, value in (
                (1, report_entry.get("report_id")),
                (2, report_entry.get("currency")),
                (3, period),
                (6, check.get("field")),
                (10, CHECK_LABELS.get(check.get("status"), "Не проверено")),
                (11, check.get("message", "")),
            ):
                _text(sheet.cell(row=row, column=column), value)
            for column in (7, 8, 9):
                sheet.cell(row=row, column=column).number_format = '#,##0.00;[Red]-#,##0.00'

    if not report_entries:
        _text(
            sheet.cell(row=2, column=1),
            "Сверка WB не проводилась или данные сверки отсутствуют.",
        )
        sheet.merge_cells("A2:K2")
    else:
        _add_table(sheet, "RxbReconciliation", len(headers))

    widths = [18, 12, 24, 18, 18, 28, 18, 18, 16, 16, 64]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.sheet_view.showGridLines = False


def build_xlsx_report(report: dict[str, Any]) -> bytes:
    """Собрать XLSX только из результата анализа, не сохраняя исходную выгрузку."""

    if not isinstance(report, dict):
        raise ValueError("Для экспорта нужен объект результата анализа.")

    workbook = Workbook()
    _summary_sheet(workbook, report)
    _candidates_sheet(workbook, report)
    _reconciliation_sheet(workbook, report)

    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


__all__ = ["build_xlsx_report"]
