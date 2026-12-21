from io import BytesIO
from pathlib import Path

import pytest
from openpyxl import Workbook

from rxb.parsing import ReportInputError, parse_report

FIXTURES = Path(__file__).parent / "fixtures"


def test_parse_semicolon_csv_with_utf8() -> None:
    parsed = parse_report((FIXTURES / "sample.csv").read_bytes(), "sample.csv")

    assert parsed.headers[0] == "Дата"
    assert len(parsed.rows) == 3
    assert parsed.row_numbers == [2, 3, 4]


def test_parse_csv_with_cp1251() -> None:
    content = "Тип операции;Сумма\nШтраф;-1200".encode("cp1251")

    parsed = parse_report(content, "report.csv")

    assert parsed.rows[0][0] == "Штраф"


def test_parse_xlsx_in_memory() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["Тип операции", "Сумма"])
    sheet.append(["Штраф", -1200])
    buffer = BytesIO()
    workbook.save(buffer)

    parsed = parse_report(buffer.getvalue(), "report.xlsx")

    assert parsed.sheet_name == sheet.title
    assert parsed.rows == [("Штраф", -1200)]


def test_reject_unsupported_extension() -> None:
    with pytest.raises(ReportInputError, match="CSV и XLSX"):
        parse_report(b"content", "report.xls")


def test_reject_empty_file() -> None:
    with pytest.raises(ReportInputError, match="пустой"):
        parse_report(b"", "empty.csv")
