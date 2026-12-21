"""Адаптер документированного WB API: детализация отчётов реализации.

Источник: POST /api/finance/v1/sales-reports/detailed.
Адаптер использует только разрешённый список полей и не копирует исходные записи целиком.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from rxb.analyzer import parse_amount

WB_ADAPTER_VERSION = "0.1.0"
MAX_WB_RECORDS = 100_000

REQUIRED_SCHEMA_KEYS = {
    "rrdId",
    "docTypeName",
    "sellerOperName",
    "bonusTypeName",
    "penalty",
    "deduction",
    "currency",
    "nmId",
}
REVIEW_TERMS = (
    "штраф",
    "удерж",
    "корректиров",
    "перерасч",
    "недостач",
    "утер",
    "поврежден",
    "невыкуп",
)
HIGH_ATTENTION_TERMS = ("штраф", "недостач", "утер", "поврежден")
MONEY_FIELDS = {
    "penalty": "штраф",
    "deduction": "удержание",
}


class WildberriesSchemaError(ValueError):
    """JSON не похож на ответ детализации финансового API Wildberries."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _money(record: dict[str, Any], field: str) -> tuple[Decimal | None, bool]:
    raw = record.get(field)
    if raw is None or _text(raw) == "":
        return Decimal("0"), False
    parsed = parse_amount(raw)
    if parsed is None:
        return None, True
    return abs(parsed), False


def _record_date(record: dict[str, Any]) -> str:
    report_date = _text(record.get("rrDate"))
    sale_date = _text(record.get("saleDt"))
    order_date = _text(record.get("orderDt"))
    return report_date or sale_date or order_date


def _priority(flags: set[str], context: str) -> str:
    if any(term in context for term in HIGH_ATTENTION_TERMS):
        return "high"
    if flags.intersection({"wb_penalty_present", "wb_deduction_present", "wb_duplicate_rrd_id"}):
        return "medium"
    return "low"


def analyze_wildberries_payload(payload: Any) -> dict[str, Any]:
    """Проверить массив JSON-записей WB API и вернуть безопасную сводку."""

    if not isinstance(payload, list):
        raise WildberriesSchemaError(
            "Ожидается JSON-массив строк из метода WB API «Детализация отчёта реализации»."
        )
    if len(payload) > MAX_WB_RECORDS:
        raise WildberriesSchemaError(
            f"В JSON больше {MAX_WB_RECORDS} записей. Разделите выгрузку на части."
        )

    records: list[dict[str, Any]] = []
    for index, row in enumerate(payload, start=1):
        if not isinstance(row, dict):
            raise WildberriesSchemaError(
                f"Запись {index} должна быть JSON-объектом с полями финансовой детализации."
            )
        if row and not (set(row) & REQUIRED_SCHEMA_KEYS):
            raise WildberriesSchemaError(
                f"У записи {index} нет распознаваемых полей детализации WB."
            )
        records.append(row)

    seen_rrd_ids: set[str] = set()
    items: list[dict[str, Any]] = []
    candidate_total = Decimal("0")

    for index, record in enumerate(records, start=1):
        rrd_id = _text(record.get("rrdId"))
        nm_id = _text(record.get("nmId"))
        currency = _text(record.get("currency"))
        bonus_type = _text(record.get("bonusTypeName"))
        seller_operation = _text(record.get("sellerOperName"))
        document_type = _text(record.get("docTypeName"))
        context = " ".join((bonus_type, seller_operation, document_type)).casefold()
        date_text = _record_date(record)

        flags: set[str] = set()
        reasons: list[str] = []
        components: dict[str, Decimal] = {}
        unreadable_fields: list[str] = []

        for field, label in MONEY_FIELDS.items():
            value, unreadable = _money(record, field)
            if unreadable:
                unreadable_fields.append(field)
                continue
            if value is not None and value > 0:
                components[field] = value
                flag = "wb_penalty_present" if field == "penalty" else "wb_deduction_present"
                flags.add(flag)
                reasons.append(
                    f"В поле {field} указано {value} {currency or 'в валюте отчёта'} "
                    f"({label}). Сверьте основание и расчёт по первичным документам."
                )

        if unreadable_fields:
            flags.add("wb_unreadable_money")
            reasons.append(
                "Не удалось прочитать денежное значение в поле(ях): "
                + ", ".join(unreadable_fields)
                + ". Проверьте исходную запись."
            )

        matched_terms = [term for term in REVIEW_TERMS if term in context]
        if matched_terms:
            flags.add("wb_operation_marker")
            reasons.append(
                "В описании типа операции есть маркер для ручной сверки: "
                + ", ".join(f"«{term}»" for term in matched_terms)
                + ". Само название не доказывает ошибку."
            )

        duplicate_rrd_id = bool(rrd_id and rrd_id in seen_rrd_ids)
        if duplicate_rrd_id:
            flags.add("wb_duplicate_rrd_id")
            reasons.append(
                f"Идентификатор строки rrdId={rrd_id} уже встречался в этом файле. "
                "Проверьте, не склеены ли страницы выгрузки с повтором."
            )
        elif rrd_id:
            seen_rrd_ids.add(rrd_id)

        if not flags:
            continue

        amount = sum(components.values(), Decimal("0"))
        if not duplicate_rrd_id:
            candidate_total += amount

        description_parts = [
            value for value in (seller_operation, bonus_type, document_type) if value
        ]
        description = " · ".join(dict.fromkeys(description_parts)) or "Финансовая операция WB"

        items.append(
            {
                "row_number": index,
                "date": date_text,
                "category": document_type or seller_operation,
                "description": description,
                "reference": "rrdId " + rrd_id if rrd_id else (("nmId " + nm_id) if nm_id else ""),
                "amount": float(amount),
                "currency": currency,
                "flags": sorted(flags),
                "reasons": reasons,
                "severity": _priority(flags, context),
                "included_in_total": not duplicate_rrd_id,
            }
        )

    return {
        "platform": "wildberries",
        "report_kind": "sales_reports_detailed",
        "rules_version": "wb-finance-" + WB_ADAPTER_VERSION,
        "rows_total": len(records),
        "candidate_rows": len(items),
        "candidate_amount_total": float(candidate_total),
        "items": items,
        "notice": (
            "Адаптер читает документированные поля финансовой детализации WB. "
            "Отмеченные штрафы и удержания — поводы для ручной сверки, а не доказательство "
            "ошибки или сумма гарантированного возврата. Логистика, хранение и комиссия "
            "не помечаются автоматически без проверки тарифа и условий."
        ),
    }
