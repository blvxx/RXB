"""Общие эвристики для выявления строк, требующих ручной проверки.

Правила не определяют законность удержания и не доказывают ошибку маркетплейса.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from rxb.parsing import ParsedReport

RULES_VERSION = "0.1.0"
MAX_REASONABLE_AMOUNT = Decimal("1000000000000000")

AMOUNT_ALIASES = (
    "сумма удержания",
    "сумма удержаний",
    "сумма операции",
    "сумма списания",
    "сумма услуги",
    "удержано",
    "amount",
    "operation amount",
    "сумма",
)
DESCRIPTION_ALIASES = (
    "описание",
    "наименование операции",
    "обоснование",
    "основание",
    "причина",
    "reason",
    "detail",
    "description",
)
CATEGORY_ALIASES = (
    "тип операции",
    "вид операции",
    "статья",
    "операция",
    "category",
    "type",
)
DATE_ALIASES = ("дата операции", "дата", "date", "operation date")
REFERENCE_ALIASES = (
    "номер заказа",
    "номер отправления",
    "идентификатор заказа",
    "заказ",
    "артикул продавца",
    "артикул",
    "order id",
    "reference",
    "sku",
)
SUSPICIOUS_TERMS = (
    "штраф",
    "удержан",
    "корректиров",
    "перерасч",
    "недостач",
    "утер",
    "поврежден",
    "компенсац",
    "невыкуп",
)
HIGH_PRIORITY_TERMS = ("штраф", "недостач", "утер", "поврежден")


class ReportSchemaError(ValueError):
    """В заголовках отчёта недостаточно данных для анализа."""


def _normalise_header(value: Any) -> str:
    text = str(value or "").strip().casefold().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", "", text)


def _find_column(headers: tuple[Any, ...], aliases: tuple[str, ...]) -> int | None:
    normalised = [_normalise_header(header) for header in headers]
    for alias in aliases:
        target = _normalise_header(alias)
        matches = [index for index, value in enumerate(normalised) if value == target]
        if len(matches) > 1:
            raise ReportSchemaError(
                f"В файле несколько колонок с заголовком «{alias}». "
                "Оставьте одну однозначную колонку или переименуйте заголовки."
            )
        if matches:
            return matches[0]
    return None


def parse_amount(value: Any) -> Decimal | None:
    """Преобразовать распространённые денежные записи в Decimal."""

    if value is None or str(value).strip() == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return None
        return amount if amount.is_finite() and abs(amount) <= MAX_REASONABLE_AMOUNT else None

    text = str(value).strip().replace("\u00a0", "").replace("\u202f", "")
    text = text.replace("−", "-").replace("–", "-").replace("—", "-")
    parenthesised = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"[^0-9,.\-]", "", text.strip("()"))
    if not cleaned or cleaned in {"-", ".", ",", "-.", "-,"}:
        return None

    if "," in cleaned and "." in cleaned:
        if cleaned.rfind(",") > cleaned.rfind("."):
            cleaned = cleaned.replace(".", "").replace(",", ".")
        else:
            cleaned = cleaned.replace(",", "")
    elif "," in cleaned:
        cleaned = cleaned.replace(",", ".")

    try:
        amount = Decimal(cleaned)
    except InvalidOperation:
        return None
    if parenthesised:
        amount = -abs(amount)
    if not amount.is_finite() or abs(amount) > MAX_REASONABLE_AMOUNT:
        return None
    return amount


def _display_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value).strip()


def _severity(flags: set[str], matched_terms: list[str]) -> str:
    if any(term in HIGH_PRIORITY_TERMS for term in matched_terms):
        return "high"
    if flags.intersection({"suspicious_keyword", "possible_duplicate", "large_amount"}):
        return "medium"
    return "low"


def analyze_report(
    report: ParsedReport,
    threshold: Decimal = Decimal("5000"),
) -> dict[str, Any]:
    """Вернуть только строки, попавшие под одно или несколько правил проверки."""

    amount_index = _find_column(report.headers, AMOUNT_ALIASES)
    if amount_index is None:
        raise ReportSchemaError(
            "Не найдена колонка с суммой. Подойдут заголовки «Сумма», "
            "«Сумма операции», «Сумма удержания» или «Amount»."
        )

    description_index = _find_column(report.headers, DESCRIPTION_ALIASES)
    category_index = _find_column(report.headers, CATEGORY_ALIASES)
    date_index = _find_column(report.headers, DATE_ALIASES)
    reference_index = _find_column(report.headers, REFERENCE_ALIASES)

    prepared: list[dict[str, Any]] = []
    for index, raw_row in enumerate(report.rows):
        row = list(raw_row)
        if len(row) < len(report.headers):
            row.extend([None] * (len(report.headers) - len(row)))

        raw_amount = row[amount_index] if amount_index < len(row) else None
        amount = parse_amount(raw_amount)
        description_parts: list[str] = []
        for column_index in (category_index, description_index):
            if column_index is None or column_index >= len(row):
                continue
            value = _display_value(row[column_index])
            if value and value not in description_parts:
                description_parts.append(value)
        description = " · ".join(description_parts)
        date_text = (
            _display_value(row[date_index])
            if date_index is not None and date_index < len(row)
            else ""
        )
        reference = (
            _display_value(row[reference_index])
            if reference_index is not None and reference_index < len(row)
            else ""
        )

        flags: set[str] = set()
        reasons: list[str] = []
        search_text = description.casefold().replace("ё", "е")
        matched_terms = [term for term in SUSPICIOUS_TERMS if term in search_text]

        if matched_terms:
            flags.add("suspicious_keyword")
            reasons.append(
                "В описании есть маркер операции, которую стоит сверить с основанием: "
                + ", ".join(f"«{term}»" for term in matched_terms)
                + "."
            )

        if amount is not None and amount < 0 and abs(amount) >= threshold:
            flags.add("large_amount")
            reasons.append(
                f"Отрицательная сумма по модулю не меньше тестового порога "
                f"{threshold:,.2f}. Порог не является нормативом."
            )

        if amount is not None and amount != 0 and not description:
            flags.add("missing_description")
            reasons.append("У ненулевой суммы нет распознанного описания операции.")

        if raw_amount is not None and str(raw_amount).strip() and amount is None:
            flags.add("unreadable_amount")
            reasons.append("Не удалось распознать сумму в этой строке.")

        row_number = (
            report.row_numbers[index]
            if index < len(report.row_numbers)
            else index + 2
        )
        prepared.append(
            {
                "row_number": row_number,
                "date": date_text,
                "category": description,
                "description": description,
                "reference": reference,
                "amount_decimal": amount,
                "flags": flags,
                "reasons": reasons,
                "matched_terms": matched_terms,
            }
        )

    seen: set[tuple[str, str, str, str]] = set()
    for item in prepared:
        amount = item["amount_decimal"]
        if amount is None:
            continue
        signature = (
            item["date"],
            item["description"].casefold(),
            str(amount.normalize()),
            item["reference"].casefold(),
        )
        if (signature[0] or signature[1] or signature[3]) and signature in seen:
            item["flags"].add("possible_duplicate")
            item["reasons"].append(
                "Похожа на ранее встречавшуюся строку по дате, описанию, сумме и ссылке. "
                "Проверьте, не является ли повтор законной отдельной операцией."
            )
        else:
            seen.add(signature)

    candidates: list[dict[str, Any]] = []
    candidate_total = Decimal("0")
    for item in prepared:
        flags = item["flags"]
        if not flags:
            continue
        amount = item["amount_decimal"]
        if amount is not None:
            candidate_total += abs(amount)
        candidates.append(
            {
                "row_number": item["row_number"],
                "date": item["date"],
                "category": item["category"],
                "description": item["description"],
                "reference": item["reference"],
                "amount": float(amount) if amount is not None else None,
                "flags": sorted(flags),
                "reasons": item["reasons"],
                "severity": _severity(flags, item["matched_terms"]),
            }
        )

    return {
        "rules_version": RULES_VERSION,
        "rows_total": len(prepared),
        "candidate_rows": len(candidates),
        "candidate_amount_total": float(candidate_total),
        "threshold": float(threshold),
        "items": candidates,
        "notice": (
            "Результат основан на общих эвристиках. Строки требуют ручной проверки; "
            "это не доказательство ошибки и не оценка суммы возврата."
        ),
    }
