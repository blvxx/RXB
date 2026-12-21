"""Чтение CSV и XLSX в память без сохранения пользовательских файлов."""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

MAX_REPORT_ROWS = 100_000
MAX_REPORT_COLUMNS = 200
MAX_XLSX_ENTRIES = 5_000
MAX_XLSX_UNCOMPRESSED_BYTES = 100 * 1024 * 1024


class ReportInputError(ValueError):
    """Файл нельзя безопасно или корректно прочитать."""


@dataclass(slots=True)
class ParsedReport:
    headers: tuple[Any, ...]
    rows: list[tuple[Any, ...]]
    row_numbers: list[int]
    sheet_name: str | None = None


def _is_empty_row(row: tuple[Any, ...] | list[Any]) -> bool:
    return all(value is None or str(value).strip() == "" for value in row)


def _decode_csv(content: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ReportInputError(
        "Не удалось прочитать CSV. Сохраните файл в UTF-8 или Windows-1251."
    )


def _parse_csv(content: bytes) -> ParsedReport:
    text = _decode_csv(content)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        reader = csv.reader(io.StringIO(text), dialect=dialect)
    except csv.Error:
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)

    headers: tuple[Any, ...] | None = None
    rows: list[tuple[Any, ...]] = []
    row_numbers: list[int] = []

    for line_number, row in enumerate(reader, start=1):
        if headers is None:
            if _is_empty_row(row):
                continue
            if len(row) > MAX_REPORT_COLUMNS:
                raise ReportInputError(
                    f"В файле слишком много колонок. Лимит: {MAX_REPORT_COLUMNS}."
                )
            headers = tuple(row)
            continue
        if _is_empty_row(row):
            continue
        if len(rows) >= MAX_REPORT_ROWS:
            raise ReportInputError(f"В файле больше {MAX_REPORT_ROWS} строк данных.")
        if len(row) > MAX_REPORT_COLUMNS:
            raise ReportInputError(
                f"В строке {line_number} слишком много колонок. "
                f"Лимит: {MAX_REPORT_COLUMNS}."
            )
        rows.append(tuple(row))
        row_numbers.append(line_number)

    if headers is None:
        raise ReportInputError("CSV-файл пустой или не содержит строки заголовков.")

    return ParsedReport(headers=headers, rows=rows, row_numbers=row_numbers)


def _validate_xlsx_container(content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_XLSX_ENTRIES:
                raise ReportInputError("В XLSX слишком много внутренних элементов.")
            uncompressed_size = sum(entry.file_size for entry in entries)
            if uncompressed_size > MAX_XLSX_UNCOMPRESSED_BYTES:
                raise ReportInputError(
                    "Распакованный размер XLSX превышает безопасный лимит 100 МБ."
                )
    except zipfile.BadZipFile as exc:
        raise ReportInputError(
            "Не удалось прочитать XLSX. Проверьте, что это корректная книга Excel."
        ) from exc


def _parse_xlsx(content: bytes) -> ParsedReport:
    _validate_xlsx_container(content)
    try:
        workbook = load_workbook(
            io.BytesIO(content),
            read_only=True,
            data_only=True,
            keep_links=False,
        )
    except (
        DefusedXmlException,
        InvalidFileException,
        zipfile.BadZipFile,
        OSError,
        ParseError,
        ValueError,
    ) as exc:
        raise ReportInputError(
            "Не удалось прочитать XLSX. Проверьте, что это корректная книга Excel."
        ) from exc

    try:
        worksheet = workbook.active
        if worksheet is None:
            raise ReportInputError("В Excel-файле нет доступного листа.")

        headers: tuple[Any, ...] | None = None
        rows: list[tuple[Any, ...]] = []
        row_numbers: list[int] = []

        for row_number, raw_row in enumerate(worksheet.iter_rows(values_only=True), start=1):
            values = tuple(raw_row)
            if row_number > MAX_REPORT_ROWS + 1:
                raise ReportInputError(f"В файле больше {MAX_REPORT_ROWS} строк данных.")
            if len(values) > MAX_REPORT_COLUMNS:
                raise ReportInputError(
                    f"В строке {row_number} слишком много колонок. "
                    f"Лимит: {MAX_REPORT_COLUMNS}."
                )
            if headers is None:
                if _is_empty_row(values):
                    continue
                headers = values
                continue
            if _is_empty_row(values):
                continue
            rows.append(values)
            row_numbers.append(row_number)

        if headers is None:
            raise ReportInputError("В Excel-файле нет строки заголовков.")

        return ParsedReport(
            headers=headers,
            rows=rows,
            row_numbers=row_numbers,
            sheet_name=worksheet.title,
        )
    finally:
        workbook.close()


def parse_report(content: bytes, filename: str) -> ParsedReport:
    """Разобрать поддерживаемый файл в табличное представление."""

    if not content:
        raise ReportInputError("Файл пустой.")

    extension = Path(filename).suffix.lower()
    if extension == ".csv":
        return _parse_csv(content)
    if extension == ".xlsx":
        return _parse_xlsx(content)
    raise ReportInputError("Поддерживаются только файлы CSV и XLSX. Формат XLS не поддерживается.")
