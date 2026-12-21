"""Сборка безопасного пакета полной сверки WB из ответов API."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

RECONCILIATION_FORMAT = "rxb.wildberries.reconciliation.v1"

REPORT_FIELDS = (
    "reportId",
    "dateFrom",
    "dateTo",
    "reportType",
    "currency",
    "retailAmountSum",
    "forPaySum",
    "deliveryServiceSum",
    "paidStorageSum",
    "paidAcceptanceSum",
    "penaltySum",
    "deductionSum",
    "additionalPaymentSum",
    "cashbackAmountSum",
    "cashbackDiscountSum",
    "cashbackCommissionChangeSum",
    "paymentSchedule",
    "bankPaymentSum",
)

DETAIL_FIELDS = (
    "reportId",
    "rrdId",
    "rrDate",
    "saleDt",
    "orderDt",
    "docTypeName",
    "sellerOperName",
    "bonusTypeName",
    "nmId",
    "currency",
    "quantity",
    "forPay",
    "deliveryService",
    "paidStorage",
    "paidAcceptance",
    "penalty",
    "deduction",
    "additionalPayment",
    "cashbackAmount",
    "cashbackDiscount",
    "cashbackCommissionChange",
)

ID_FIELDS = {"reportId", "rrdId", "nmId"}
MONEY_FIELDS = {
    "retailAmountSum",
    "forPaySum",
    "deliveryServiceSum",
    "paidStorageSum",
    "paidAcceptanceSum",
    "penaltySum",
    "deductionSum",
    "additionalPaymentSum",
    "cashbackAmountSum",
    "cashbackDiscountSum",
    "cashbackCommissionChangeSum",
    "paymentSchedule",
    "bankPaymentSum",
    "forPay",
    "deliveryService",
    "paidStorage",
    "paidAcceptance",
    "penalty",
    "deduction",
    "additionalPayment",
    "cashbackAmount",
    "cashbackDiscount",
    "cashbackCommissionChange",
}


class WildberriesPackageError(ValueError):
    """Входные ответы WB невозможно собрать в пакет RXB."""


def _date(value: str, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise WildberriesPackageError(
            f"Поле {field} должно быть датой в формате YYYY-MM-DD."
        ) from exc


def _safe_value(field: str, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if field in ID_FIELDS:
        if not isinstance(value, (str, int)):
            raise WildberriesPackageError(f"Поле {field} должно быть строковым или целым ID.")
        return str(value)
    if field in MONEY_FIELDS:
        if isinstance(value, Decimal):
            return str(value)
        if isinstance(value, (int, float)):
            return str(value)
        if isinstance(value, str):
            return value
        raise WildberriesPackageError(f"Денежное поле {field} имеет неподдерживаемый тип.")
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (str, int, float)):
        return value
    return str(value)


def _project(record: dict[str, Any], allowed_fields: tuple[str, ...]) -> dict[str, Any]:
    return {
        field: _safe_value(field, record[field])
        for field in allowed_fields
        if field in record
    }


def _page_records(
    pages: list[list[dict[str, Any]]],
    page_name: str,
) -> list[dict[str, Any]]:
    if not isinstance(pages, list) or not pages:
        raise WildberriesPackageError(f"Не переданы страницы {page_name}.")
    records: list[dict[str, Any]] = []
    for page_number, page in enumerate(pages, start=1):
        if not isinstance(page, list):
            raise WildberriesPackageError(
                f"Страница {page_name} №{page_number} должна быть JSON-массивом."
            )
        if any(not isinstance(record, dict) for record in page):
            raise WildberriesPackageError(
                f"Страница {page_name} №{page_number} содержит не-объект."
            )
        records.extend(page)
    return records


def build_reconciliation_package(
    report_pages: list[list[dict[str, Any]]],
    detail_pages: list[list[dict[str, Any]]],
    *,
    date_from: str,
    date_to: str,
    period: str,
    reports_final_http_status: int,
    details_final_http_status: int,
) -> dict[str, Any]:
    """Объединить страницы API и оставить только разрешённые для RXB поля."""

    start = _date(date_from, "date_from")
    end = _date(date_to, "date_to")
    if start > end:
        raise WildberriesPackageError("date_from не может быть позже date_to.")
    if period not in {"weekly", "daily"}:
        raise WildberriesPackageError("period должен быть weekly или daily.")
    for name, status in (
        ("reports_final_http_status", reports_final_http_status),
        ("details_final_http_status", details_final_http_status),
    ):
        if type(status) is not int or status not in {200, 204, 400, 401, 402, 403, 404, 429}:
            raise WildberriesPackageError(f"{name} содержит неподдерживаемый HTTP-статус.")

    reports = _page_records(report_pages, "списка отчётов")
    details = _page_records(detail_pages, "детализации")
    if not reports:
        raise WildberriesPackageError(
            "Список отчётов пуст. Проверьте даты, period и права Finance-токена."
        )
    if len(details) > 100_000:
        raise WildberriesPackageError(
            "В детализации больше 100 000 строк — разделите период на меньшие интервалы."
        )

    safe_reports: list[dict[str, Any]] = []
    for index, report in enumerate(reports, start=1):
        safe_report = _project(report, REPORT_FIELDS)
        required = ("reportId", "dateFrom", "dateTo", "currency")
        if any(not safe_report.get(field) for field in required):
            raise WildberriesPackageError(
                f"В сводной записи №{index} отсутствует reportId, dateFrom, dateTo или currency."
            )
        safe_reports.append(safe_report)

    safe_details: list[dict[str, Any]] = []
    for index, detail in enumerate(details, start=1):
        safe_detail = _project(detail, DETAIL_FIELDS)
        required = ("reportId", "rrdId", "currency")
        if any(not safe_detail.get(field) for field in required):
            raise WildberriesPackageError(
                f"В строке детализации №{index} отсутствует reportId, rrdId или currency. "
                "Проверьте, что эти поля включены в fields."
            )
        safe_details.append(safe_detail)

    return {
        "format": RECONCILIATION_FORMAT,
        "export": {
            "source": "local_api_client",
            "date_from": date_from,
            "date_to": date_to,
            "period": period,
            "reports_final_http_status": reports_final_http_status,
            "details_final_http_status": details_final_http_status,
            "reports_pages_received": len(report_pages),
            "details_pages_received": len(detail_pages),
            "reports_records_received": len(safe_reports),
            "details_records_received": len(safe_details),
        },
        "reports": safe_reports,
        "details": safe_details,
    }
