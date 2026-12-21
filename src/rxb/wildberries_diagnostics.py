"""Безопасная агрегированная диагностика пакета финансовой сверки WB."""

from __future__ import annotations

from typing import Any

from rxb.adapters.wildberries.finance import (
    RECONCILIATION_FORMAT,
    WildberriesSchemaError,
    analyze_wildberries_payload,
)


def _count_status(items: list[dict[str, Any]], status: str) -> int:
    return sum(1 for item in items if item.get("status") == status)


def _as_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def build_safe_diagnostics(payload: Any) -> dict[str, int | str | bool]:
    """Вернуть только агрегаты, пригодные для передачи без исходного пакета."""

    if not isinstance(payload, dict) or payload.get("format") != RECONCILIATION_FORMAT:
        raise WildberriesSchemaError(
            "Для диагностики нужен полный пакет финансовой сверки RXB."
        )

    result = analyze_wildberries_payload(payload)
    integrity = result["integrity"]
    reconciliation = result["reconciliation"]
    integrity_diagnostics = integrity.get("diagnostics", {})
    reports = reconciliation.get("reports", [])

    checks = [
        check
        for report in reports
        for check in report.get("checks", [])
        if check.get("field") != "retailAmountSum"
    ]

    return {
        "integrity_status": str(integrity.get("status", "unknown")),
        "reconciliation_status": str(reconciliation.get("status", "unknown")),
        "reports_count": _as_int(integrity.get("reports_in_summary")),
        "details_rows_received": _as_int(integrity.get("details_rows_received")),
        "details_rows_unique": _as_int(integrity.get("details_rows_unique")),
        "reports_pagination_complete": integrity.get("reports_final_http_status") == 204,
        "details_pagination_complete": integrity.get("details_final_http_status") == 204,
        "reports_matched": _count_status(reports, "matched"),
        "reports_mismatch": _count_status(reports, "mismatch"),
        "reports_partial": _count_status(reports, "partial"),
        "checks_matched": _count_status(checks, "match"),
        "checks_mismatch": _count_status(checks, "mismatch"),
        "checks_not_checked": _count_status(checks, "not_checked"),
        "quantity_rows_checked": sum(
            1 for report in reports if report.get("quantity_two_rows_status") == "checked"
        ),
        "quantity_rows_not_checked": sum(
            1 for report in reports if report.get("quantity_two_rows_status") != "checked"
        ),
        "identical_duplicates_removed": _as_int(
            integrity.get("identical_duplicates_removed")
        ),
        "conflicting_duplicate_keys": _as_int(
            integrity_diagnostics.get("conflicting_duplicate_keys_count")
        ),
        "missing_detail_groups": _as_int(
            integrity_diagnostics.get("missing_detail_groups_count")
        ),
        "unexpected_detail_groups": _as_int(
            integrity_diagnostics.get("unexpected_detail_groups_count")
        ),
        "currency_mismatch_groups": _as_int(
            integrity_diagnostics.get("currency_mismatch_groups_count")
        ),
        "uncovered_reports": _as_int(integrity_diagnostics.get("uncovered_reports_count")),
        "issues_count": len(integrity.get("issues", [])),
        "warnings_count": len(integrity.get("warnings", [])),
        "retail_amount_sum_not_checked": len(reports),
    }


def format_safe_diagnostics(summary: dict[str, int | str | bool]) -> str:
    """Отформатировать агрегаты без денежных значений и идентификаторов."""

    integrity_labels = {
        "complete": "полная",
        "incomplete": "неполная",
        "not_verified": "не подтверждена",
    }
    reconciliation_labels = {
        "matched": "контрольные суммы совпали",
        "mismatch": "есть расхождения",
        "partial": "частичная",
        "not_ready": "не готова к сверке",
        "not_checked": "не выполнялась",
    }

    def number(key: str) -> int:
        value = summary.get(key, 0)
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    reports_pagination = (
        "подтверждена (HTTP 204)"
        if summary.get("reports_pagination_complete") is True
        else "не подтверждена"
    )
    details_pagination = (
        "подтверждена (HTTP 204)"
        if summary.get("details_pagination_complete") is True
        else "не подтверждена"
    )
    integrity_status = str(summary.get("integrity_status", "unknown"))
    reconciliation_status = str(summary.get("reconciliation_status", "unknown"))

    lines = [
        "RXB — локальная диагностика пакета Wildberries",
        "",
        f"Полнота выгрузки: {integrity_labels.get(integrity_status, 'неизвестно')}",
        f"Сверка: {reconciliation_labels.get(reconciliation_status, 'неизвестно')}",
        f"Сводка отчётов: {reports_pagination}",
        f"Детализация: {details_pagination}",
        f"Отчётов в пакете: {number('reports_count')}",
        (
            f"Строк детализации: {number('details_rows_received')} "
            f"(уникальных: {number('details_rows_unique')})"
        ),
        (
            "Результаты отчётов: "
            f"совпало — {number('reports_matched')}; "
            f"расхождения — {number('reports_mismatch')}; "
            f"частично — {number('reports_partial')}."
        ),
        (
            "Контрольные проверки: "
            f"совпало — {number('checks_matched')}; "
            f"расхождения — {number('checks_mismatch')}; "
            f"не проверено — {number('checks_not_checked')}."
        ),
        (
            "Проверка строк quantity=2: "
            f"проверено отчётов — {number('quantity_rows_checked')}; "
            f"не проверено — {number('quantity_rows_not_checked')}."
        ),
        (
            "Повторы: "
            f"одинаковых строк удалено — {number('identical_duplicates_removed')}; "
            f"конфликтующих пар — {number('conflicting_duplicate_keys')}."
        ),
        "Причины неполноты (только количество):",
        f"  нет групп детализации — {number('missing_detail_groups')}",
        f"  неожиданные группы — {number('unexpected_detail_groups')}",
        f"  несовпадение валютных групп — {number('currency_mismatch_groups')}",
        f"  отчёты вне диапазона выгрузки — {number('uncovered_reports')}",
        (
            "Предупреждений: "
            f"{number('warnings_count')}; проблем: {number('issues_count')}."
        ),
        (
            "retailAmountSum: не проверяется автоматически "
            f"({number('retail_amount_sum_not_checked')} отч.)."
        ),
        "",
        "Вывод не содержит суммы, валюты, даты, идентификаторы и строки операций.",
        (
            "Техническая сверка подтверждает только согласованность загруженных полей; "
            "она не доказывает ошибку или отсутствие ошибки маркетплейса."
        ),
    ]

    if integrity_status == "complete" and reconciliation_status == "matched":
        lines.insert(2, "Технический итог: пакет полный, реализованные контрольные суммы совпали.")
    else:
        lines.insert(2, "Технический итог: пакет требует дополнительной проверки.")

    return "\n".join(lines)


def safe_diagnostics_exit_code(summary: dict[str, int | str | bool]) -> int:
    """0 — полная структура и совпавшая сверка; 1 — нужна проверка."""

    return (
        0
        if summary.get("integrity_status") == "complete"
        and summary.get("reconciliation_status") == "matched"
        else 1
    )
