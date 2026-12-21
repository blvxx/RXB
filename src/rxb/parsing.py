"""Чтение CSV и XLSX без сохранения исходного файла на диск."""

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
        source_rows = list(csv.reader(io.StringIO(text), dialect=dialect))
    except csv.Error:
        delimiter = ";" if sample.count(";") > sample.count(",") else ","
        source_rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))

    header_position = next(
        (index for index, row in enumerate(source_rows) if not _is_empty_row(row)),
        None,
    )
    if header_position is None:
        raise ReportInputError("CSV-файл пустой или не содержит строки заголовков.")

    headers = tuple(source_rows[header_position])
    rows: list[tuple[Any, ...]] = []
    row_numbers: list[int] = []
    for index, row in enumerate(source_rows[header_position + 1 :], start=header_position + 2):
        if _is_empty_row(row):
            continue
        rows.append(tuple(row))
        row_numbers.append(index)

    return ParsedReport(headers=headers, rows=rows, row_numbers=row_numbers)


def _parse_xlsx(content: bytes) -> ParsedReport:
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

        header: tuple[Any, ...] | None = None
        rows: list[tuple[Any, ...]] = []
        row_numbers: list[int] = []

        for row_number, raw_row in enumerate(worksheet.iter_rows(values_only=True), start=1):
            values = tuple(raw_row)
            if header is None:
                if _is_empty_row(values):
                    continue
                header = values
                continue
            if _is_empty_row(values):
                continue
            rows.append(values)
            row_numbers.append(row_number)

        if header is None:
            raise ReportInputError("В Excel-файле нет строки заголовков.")

        return ParsedReport(
            headers=header,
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
