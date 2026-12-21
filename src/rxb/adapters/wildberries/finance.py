"""Адаптер документированного WB API: финансовая детализация и сверка отчётов."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from rxb.analyzer import parse_amount

WB_ADAPTER_VERSION = "0.2.0"
MAX_WB_RECORDS = 100_000
RECONCILIATION_FORMAT = "rxb.wildberries.reconciliation.v1"
MONEY_TOLERANCE = Decimal("0.01")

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

# Формулы сверки ниже повторяют правила из актуальной инструкции WB.
# retailAmountSum намеренно не рассчитывается: инструкция сверки не задаёт
# для этого поля достаточно однозначную формулу по строкам детализации.
DETAIL_SUM_CHECKS = (
    ("forPaySum", "forPay", "sales_minus_returns"),
    ("deliveryServiceSum", "deliveryService", "sum"),
    ("paidStorageSum", "paidStorage", "sum"),
    ("paidAcceptanceSum", "paidAcceptance", "sum"),
    ("penaltySum", "penalty", "sum"),
    ("deductionSum", "deduction", "sum"),
    ("additionalPaymentSum", "additionalPayment", "sum"),
    ("cashbackAmountSum", "cashbackAmount", "sales_minus_returns"),
    ("cashbackDiscountSum", "cashbackDiscount", "sales_minus_returns"),
    (
        "cashbackCommissionChangeSum",
        "cashbackCommissionChange",
        "sales_minus_returns",
    ),
)
BANK_PAYMENT_COMPONENTS = (
    "deliveryServiceSum",
    "paidStorageSum",
    "paidAcceptanceSum",
    "penaltySum",
    "deductionSum",
    "additionalPaymentSum",
    "cashbackAmountSum",
    "cashbackCommissionChangeSum",
    "paymentSchedule",
)


class WildberriesSchemaError(ValueError):
    """JSON не похож на ответ или пакет финансовой сверки WB."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _identifier(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    text = str(value).strip()
    return text if text.isdigit() else ""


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


def _validate_detail_rows(payload: Any) -> list[dict[str, Any]]:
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
    return records


def _analyze_detail_rows(records: list[dict[str, Any]]) -> dict[str, Any]:
    seen_keys: set[tuple[str, str]] = set()
    items: list[dict[str, Any]] = []
    candidate_totals_by_currency: dict[str, Decimal] = {}

    for index, record in enumerate(records, start=1):
        rrd_id = _identifier(record.get("rrdId"))
        report_id = _identifier(record.get("reportId"))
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

        duplicate_key = (report_id, rrd_id)
        duplicate_rrd_id = bool(rrd_id and duplicate_key in seen_keys)
        if duplicate_rrd_id:
            flags.add("wb_duplicate_rrd_id")
            key_label = f"reportId={report_id}, rrdId={rrd_id}" if report_id else f"rrdId={rrd_id}"
            reasons.append(
                f"Ключ строки ({key_label}) уже встречался в этом файле. "
                "Проверьте повтор страницы или объединение выгрузок."
            )
        elif rrd_id:
            seen_keys.add(duplicate_key)

        if not flags:
            continue

        amount = sum(components.values(), Decimal("0"))
        if not duplicate_rrd_id:
            currency_key = currency or "Валюта не указана"
            candidate_totals_by_currency[currency_key] = (
                candidate_totals_by_currency.get(currency_key, Decimal("0")) + amount
            )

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
        "candidate_amount_total": (
            0.0
            if not candidate_totals_by_currency
            else (
                float(next(iter(candidate_totals_by_currency.values())))
                if len(candidate_totals_by_currency) == 1
                else None
            )
        ),
        "candidate_amount_totals_by_currency": {
            currency: float(amount)
            for currency, amount in sorted(candidate_totals_by_currency.items())
        },
        "items": items,
        "notice": (
            "Адаптер читает документированные поля финансовой детализации WB. "
            "Отмеченные штрафы и удержания — поводы для ручной сверки, а не доказательство "
            "ошибки или сумма гарантированного возврата. Логистика, хранение и комиссия "
            "не помечаются автоматически без проверки тарифа и условий."
        ),
    }


def _parse_date(value: Any, field: str) -> date:
    text = _text(value)
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise WildberriesSchemaError(
            f"В пакете сверки поле {field} должно содержать дату YYYY-MM-DD."
        ) from exc


def _decimal(value: Any) -> Decimal | None:
    if value is None or _text(value) == "":
        return None
    return parse_amount(value)


def _number(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _check_total(
    summary: dict[str, Any],
    rows: list[dict[str, Any]],
    summary_field: str,
    detail_field: str,
    mode: str,
) -> dict[str, Any]:
    expected = _decimal(summary.get(summary_field))
    if expected is None:
        return {
            "field": summary_field,
            "detail_field": detail_field,
            "status": "not_checked",
            "expected": None,
            "actual": None,
            "difference": None,
            "message": "В сводке нет числового значения для сравнения.",
        }

    if any(detail_field not in row for row in rows):
        return {
            "field": summary_field,
            "detail_field": detail_field,
            "status": "not_checked",
            "expected": _number(expected),
            "actual": None,
            "difference": None,
            "message": f"В детализации отсутствует поле {detail_field}; проверьте параметр fields.",
        }

    actual = Decimal("0")
    for row in rows:
        parsed = _decimal(row.get(detail_field))
        if parsed is None:
            return {
                "field": summary_field,
                "detail_field": detail_field,
                "status": "not_checked",
                "expected": _number(expected),
                "actual": None,
                "difference": None,
                "message": f"Поле {detail_field} содержит пустое или нечитаемое значение.",
            }

        if mode == "sales_minus_returns":
            document_type = _text(row.get("docTypeName")).casefold()
            if document_type == "продажа":
                actual += abs(parsed)
            elif document_type == "возврат":
                actual -= abs(parsed)
            elif parsed != 0:
                return {
                    "field": summary_field,
                    "detail_field": detail_field,
                    "status": "not_checked",
                    "expected": _number(expected),
                    "actual": None,
                    "difference": None,
                    "message": (
                        f"Для ненулевого {detail_field} встретился тип документа "
                        "кроме «Продажа» и «Возврат»."
                    ),
                }
        else:
            actual += parsed

    difference = actual - expected
    matched = abs(difference) <= MONEY_TOLERANCE
    return {
        "field": summary_field,
        "detail_field": detail_field,
        "status": "match" if matched else "mismatch",
        "expected": _number(expected),
        "actual": _number(actual),
        "difference": _number(difference),
        "message": (
            "Суммы совпадают в пределах 0,01."
            if matched
            else "Сумма детализации отличается от контрольной суммы сводки."
        ),
    }


def _check_bank_payment(summary: dict[str, Any]) -> dict[str, Any]:
    expected = _decimal(summary.get("bankPaymentSum"))
    if expected is None:
        return {
            "field": "bankPaymentSum",
            "status": "not_checked",
            "expected": None,
            "actual": None,
            "difference": None,
            "message": "В сводке отсутствует bankPaymentSum.",
        }

    required_fields = ("forPaySum", *BANK_PAYMENT_COMPONENTS)
    values: dict[str, Decimal] = {}
    for field in required_fields:
        parsed = _decimal(summary.get(field))
        if parsed is None:
            return {
                "field": "bankPaymentSum",
                "status": "not_checked",
                "expected": _number(expected),
                "actual": None,
                "difference": None,
                "message": f"Для расчёта bankPaymentSum нет числового поля {field}.",
            }
        values[field] = parsed

    calculated = values["forPaySum"] - sum(
        (values[field] for field in BANK_PAYMENT_COMPONENTS),
        Decimal("0"),
    )
    difference = calculated - expected
    matched = abs(difference) <= MONEY_TOLERANCE
    return {
        "field": "bankPaymentSum",
        "status": "match" if matched else "mismatch",
        "expected": _number(expected),
        "actual": _number(calculated),
        "difference": _number(difference),
        "message": (
            "Формула выплаты сходится в пределах 0,01."
            if matched
            else "Расчётная выплата отличается от bankPaymentSum."
        ),
    }


def analyze_wildberries_package(payload: Any) -> dict[str, Any]:
    """Проверить пакет деталей, сводки отчётов и метаданных полной выгрузки."""

    if not isinstance(payload, dict) or payload.get("format") != RECONCILIATION_FORMAT:
        raise WildberriesSchemaError(
            f"Для полной сверки нужен пакет формата {RECONCILIATION_FORMAT!r}."
        )

    export = payload.get("export")
    reports_raw = payload.get("reports")
    details_raw = payload.get("details")
    if not isinstance(export, dict):
        raise WildberriesSchemaError("В пакете сверки отсутствует объект export.")
    if not isinstance(reports_raw, list) or not reports_raw:
        raise WildberriesSchemaError("В пакете сверки должен быть непустой массив reports.")
    if len(reports_raw) > MAX_WB_RECORDS:
        raise WildberriesSchemaError(f"В reports больше {MAX_WB_RECORDS} отчётов.")
    details = _validate_detail_rows(details_raw)

    date_from = _parse_date(export.get("date_from"), "export.date_from")
    date_to = _parse_date(export.get("date_to"), "export.date_to")
    if date_from > date_to:
        raise WildberriesSchemaError("export.date_from не может быть позже export.date_to.")
    period = _text(export.get("period"))
    if period not in {"weekly", "daily"}:
        raise WildberriesSchemaError("export.period должен быть weekly или daily.")

    reports: list[dict[str, Any]] = []
    summary_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for index, report in enumerate(reports_raw, start=1):
        if not isinstance(report, dict):
            raise WildberriesSchemaError(f"Элемент reports[{index - 1}] должен быть объектом.")
        report_id = _identifier(report.get("reportId"))
        currency = _text(report.get("currency"))
        if not report_id or not currency:
            raise WildberriesSchemaError(f"В reports[{index - 1}] обязательны reportId и currency.")
        report_start = _parse_date(report.get("dateFrom"), f"reports[{index - 1}].dateFrom")
        report_end = _parse_date(report.get("dateTo"), f"reports[{index - 1}].dateTo")
        if report_start > report_end:
            raise WildberriesSchemaError(f"В reports[{index - 1}] дата dateFrom позже dateTo.")
        key = (report_id, currency)
        if key in summary_by_key:
            raise WildberriesSchemaError(
                f"Сводка содержит повтор reportId={report_id} и currency={currency}."
            )
        summary_by_key[key] = report
        reports.append(
            {
                "report_id": report_id,
                "currency": currency,
                "date_from": report_start,
                "date_to": report_end,
                "summary": report,
            }
        )

    # Дедупликация выполняется по паре из документации WB: (reportId, rrdId).
    unique_details: list[dict[str, Any]] = []
    seen_rows: dict[tuple[str, str], dict[str, Any]] = {}
    identical_duplicates = 0
    conflicting_duplicates: set[tuple[str, str]] = set()
    for index, row in enumerate(details, start=1):
        report_id = _identifier(row.get("reportId"))
        rrd_id = _identifier(row.get("rrdId"))
        currency = _text(row.get("currency"))
        if not report_id or not rrd_id or not currency:
            raise WildberriesSchemaError(
                f"В details[{index - 1}] обязательны числовые/string ID reportId, rrdId и currency."
            )
        key = (report_id, rrd_id)
        previous = seen_rows.get(key)
        if previous is None:
            seen_rows[key] = row
            unique_details.append(row)
        elif previous == row:
            identical_duplicates += 1
        else:
            conflicting_duplicates.add(key)

    detail_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    currency_mismatches: set[tuple[str, str]] = set()
    for row in unique_details:
        report_id = _identifier(row.get("reportId"))
        currency = _text(row.get("currency"))
        key = (report_id, currency)
        detail_groups.setdefault(key, []).append(row)
        if key not in summary_by_key and any(k[0] == report_id for k in summary_by_key):
            currency_mismatches.add(key)

    missing_groups = sorted(set(summary_by_key) - set(detail_groups))
    unexpected_groups = sorted(set(detail_groups) - set(summary_by_key))
    missing_report_ids = sorted({report_id for report_id, _ in missing_groups})
    unexpected_report_ids = sorted({report_id for report_id, _ in unexpected_groups})

    issues: list[str] = []
    warnings: list[str] = []
    detail_status = export.get("details_final_http_status")
    reports_status = export.get("reports_final_http_status")
    if type(detail_status) is not int or detail_status != 204:
        issues.append("Не подтверждён финальный HTTP 204 после выгрузки страниц детализации.")
    if type(reports_status) is not int or reports_status != 204:
        issues.append("Не подтверждён финальный HTTP 204 после получения списка отчётов.")

    uncovered_reports = [
        report
        for report in reports
        if date_from > report["date_from"] or date_to < report["date_to"]
    ]
    for report in uncovered_reports:
        issues.append(
            f"Диапазон {date_from.isoformat()} — {date_to.isoformat()} "
            f"не покрывает отчёт {report['report_id']} "
            f"({report['date_from'].isoformat()} — {report['date_to'].isoformat()})."
        )

    def _group_sample(groups: list[tuple[str, str]], limit: int = 5) -> str:
        sample = [
            f"reportId={report_id}, валюта={currency}"
            for report_id, currency in groups[:limit]
        ]
        suffix = f"; ещё групп: {len(groups) - limit}" if len(groups) > limit else ""
        return "; ".join(sample) + suffix

    def _duplicate_sample(keys: set[tuple[str, str]], limit: int = 5) -> str:
        ordered = sorted(keys)
        sample = [
            f"reportId={report_id}, rrdId={rrd_id}"
            for report_id, rrd_id in ordered[:limit]
        ]
        suffix = f"; ещё пар: {len(ordered) - limit}" if len(ordered) > limit else ""
        return "; ".join(sample) + suffix

    if missing_groups:
        issues.append(
            f"Нет строк детализации для {len(missing_groups)} групп сводки: "
            f"{_group_sample(missing_groups)}."
        )
    if unexpected_groups:
        issues.append(
            f"В детализации найдено {len(unexpected_groups)} групп, которых нет в сводке: "
            f"{_group_sample(unexpected_groups)}."
        )
    if currency_mismatches:
        mismatch_groups = sorted(currency_mismatches)
        issues.append(
            f"Для {len(mismatch_groups)} групп reportId не совпадает валюта сводки и детализации: "
            f"{_group_sample(mismatch_groups)}."
        )
    if conflicting_duplicates:
        issues.append(
            f"Найдено {len(conflicting_duplicates)} конфликтующих пар (reportId, rrdId): "
            f"{_duplicate_sample(conflicting_duplicates)}. Сверка неоднозначна."
        )
    if identical_duplicates:
        warnings.append(
            f"Найдено {identical_duplicates} точных повторов строк; "
            "для сумм оставлен один экземпляр каждого."
        )

    completeness_ok = not issues
    integrity = {
        "status": "complete" if completeness_ok else "incomplete",
        "details_final_http_status": detail_status,
        "reports_final_http_status": reports_status,
        "requested_date_from": date_from.isoformat(),
        "requested_date_to": date_to.isoformat(),
        "period": period,
        "reports_in_summary": len(reports),
        "details_rows_received": len(details),
        "details_rows_unique": len(unique_details),
        "reports_pages_received": export.get("reports_pages_received"),
        "details_pages_received": export.get("details_pages_received"),
        "identical_duplicates_removed": identical_duplicates,
        "conflicting_duplicate_keys": len(conflicting_duplicates),
        "missing_report_ids": missing_report_ids,
        "unexpected_report_ids": unexpected_report_ids,
        "diagnostics": {
            "missing_detail_groups_count": len(missing_groups),
            "missing_detail_groups_sample": [
                {"report_id": report_id, "currency": currency}
                for report_id, currency in missing_groups[:20]
            ],
            "unexpected_detail_groups_count": len(unexpected_groups),
            "unexpected_detail_groups_sample": [
                {"report_id": report_id, "currency": currency}
                for report_id, currency in unexpected_groups[:20]
            ],
            "currency_mismatch_groups_count": len(currency_mismatches),
            "conflicting_duplicate_keys_count": len(conflicting_duplicates),
            "conflicting_duplicate_keys_sample": [
                {"report_id": report_id, "rrd_id": rrd_id}
                for report_id, rrd_id in sorted(conflicting_duplicates)[:20]
            ],
            "uncovered_reports_count": len(uncovered_reports),
            "uncovered_report_ids_sample": [
                report["report_id"] for report in uncovered_reports[:20]
            ],
        },
        "issues": issues,
        "warnings": warnings,
        "metadata_note": (
            "HTTP-статусы получены локальным скриптом RXB из ответов WB API."
            if export.get("source") == "local_api_client"
            else (
                "HTTP-статусы и параметры диапазона переданы в пакете пользователем; "
                "RXB не проверяет их напрямую."
            )
        ),
    }

    report_results: list[dict[str, Any]] = []
    all_check_statuses: list[str] = []
    for report in reports:
        report_id = report["report_id"]
        currency = report["currency"]
        key = (report_id, currency)
        rows = detail_groups.get(key, [])
        row_conflict = any(conflict[0] == report_id for conflict in conflicting_duplicates)
        quantity_is_complete = bool(rows) and all(
            _decimal(row.get("quantity")) is not None for row in rows
        )
        quantity_two_rows_count = (
            sum(1 for row in rows if _decimal(row.get("quantity")) == Decimal("2"))
            if quantity_is_complete
            else None
        )

        checks: list[dict[str, Any]] = []
        if rows and not row_conflict:
            for summary_field, detail_field, mode in DETAIL_SUM_CHECKS:
                checks.append(
                    _check_total(
                        report["summary"],
                        rows,
                        summary_field,
                        detail_field,
                        mode,
                    )
                )
        else:
            for summary_field, detail_field, _mode in DETAIL_SUM_CHECKS:
                checks.append(
                    {
                        "field": summary_field,
                        "detail_field": detail_field,
                        "status": "not_checked",
                        "expected": _number(_decimal(report["summary"].get(summary_field))),
                        "actual": None,
                        "difference": None,
                        "message": (
                            "Нет строк детализации для этого отчёта."
                            if not rows
                            else (
                                "Есть конфликтующие повторы строк; "
                                "сначала устраните неоднозначность."
                            )
                        ),
                    }
                )

        checks.append(
            {
                "field": "retailAmountSum",
                "detail_field": "retailAmount",
                "status": "not_checked",
                "expected": _number(_decimal(report["summary"].get("retailAmountSum"))),
                "actual": None,
                "difference": None,
                "message": (
                    "Показатель выводится для ориентира; автоматическая формула сверки "
                    "пока не реализована."
                ),
            }
        )

        if row_conflict or not rows:
            bank_check = {
                "field": "bankPaymentSum",
                "status": "not_checked",
                "expected": _number(_decimal(report["summary"].get("bankPaymentSum"))),
                "actual": None,
                "difference": None,
                "message": (
                    "Нет строк детализации для этого отчёта."
                    if not rows
                    else "Есть конфликтующие повторы строк; сначала устраните неоднозначность."
                ),
            }
        else:
            bank_check = _check_bank_payment(report["summary"])
        checks.append(bank_check)
        checked_statuses = [
            check["status"] for check in checks if check["field"] != "retailAmountSum"
        ]
        all_check_statuses.extend(checked_statuses)

        if "mismatch" in checked_statuses:
            report_status = "mismatch"
        elif checked_statuses and all(status == "match" for status in checked_statuses):
            report_status = "matched"
        else:
            report_status = "partial"

        report_results.append(
            {
                "report_id": report_id,
                "currency": currency,
                "report_type": report["summary"].get("reportType"),
                "date_from": report["date_from"].isoformat(),
                "date_to": report["date_to"].isoformat(),
                "rows_count": len(rows),
                "quantity_two_rows_count": quantity_two_rows_count,
                "quantity_two_rows_status": "checked" if quantity_is_complete else "not_checked",
                "status": report_status,
                "checks": checks,
                "retail_amount_sum": _number(_decimal(report["summary"].get("retailAmountSum"))),
                "retail_amount_status": "not_checked",
            }
        )

    if not completeness_ok:
        overall_reconciliation_status = "not_ready"
    elif "mismatch" in all_check_statuses:
        overall_reconciliation_status = "mismatch"
    elif all(status == "match" for status in all_check_statuses):
        overall_reconciliation_status = "matched"
    else:
        overall_reconciliation_status = "partial"

    result = _analyze_detail_rows(details)
    result["integrity"] = integrity
    result["reconciliation"] = {
        "status": overall_reconciliation_status,
        "tolerance": float(MONEY_TOLERANCE),
        "reports": report_results,
        "notice": (
            "Сверка выполнена по документированным формулам WB и группировке reportId/currency. "
            "Она проверяет согласованность загруженных данных, но сама по себе "
            "не доказывает ошибку WB."
        ),
    }
    return result


def analyze_wildberries_payload(payload: Any) -> dict[str, Any]:
    """Проверить JSON-массив детализации или пакет полной сверки RXB."""

    if isinstance(payload, dict):
        return analyze_wildberries_package(payload)
    records = _validate_detail_rows(payload)
    result = _analyze_detail_rows(records)
    result["integrity"] = {
        "status": "not_verified",
        "issues": [
            "Загружен только массив детализации без списка сводных отчётов и метаданных пагинации."
        ],
        "warnings": [],
    }
    result["reconciliation"] = {
        "status": "not_checked",
        "reports": [],
        "notice": "Для полной сверки загрузите пакет RXB с детализацией, сводкой и HTTP-статусами.",
    }
    return result
