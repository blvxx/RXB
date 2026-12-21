import json
from pathlib import Path

import pytest

from rxb.adapters.wildberries.finance import WildberriesSchemaError
from rxb.wildberries_diagnostics import (
    build_safe_diagnostics,
    format_safe_diagnostics,
    safe_diagnostics_exit_code,
)

FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "wildberries_reconciliation_package.json"
)


def _load_package() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_safe_diagnostics_reports_aggregate_statuses_only() -> None:
    summary = build_safe_diagnostics(_load_package())

    assert summary["integrity_status"] == "complete"
    assert summary["reconciliation_status"] == "matched"
    assert summary["reports_count"] == 1
    assert summary["details_rows_received"] == 2
    assert summary["details_rows_unique"] == 2
    assert summary["reports_pagination_complete"] is True
    assert summary["details_pagination_complete"] is True
    assert summary["checks_mismatch"] == 0
    assert safe_diagnostics_exit_code(summary) == 0


def test_safe_diagnostics_output_does_not_expose_sensitive_values() -> None:
    package = _load_package()
    package["export"]["seller_name"] = "PRIVATE_SELLER_NAME"
    package["export"]["access_token"] = "PRIVATE_ACCESS_TOKEN"
    package["reports"][0]["bankPaymentSum"] = "9876543.21"
    package["details"][0]["penalty"] = "7654321.09"
    package["details"][0]["ppvzSupplierInn"] = "PRIVATE_INN"

    output = format_safe_diagnostics(build_safe_diagnostics(package))

    for private_value in (
        "PRIVATE_SELLER_NAME",
        "PRIVATE_ACCESS_TOKEN",
        "PRIVATE_INN",
        "9876543.21",
        "7654321.09",
        "700001",
        "990101",
        "RUB",
        "2026-03-16",
        "reportId",
        "rrdId",
    ):
        assert private_value not in output


def test_incomplete_package_returns_attention_exit_code() -> None:
    package = _load_package()
    package["export"]["details_final_http_status"] = 429

    summary = build_safe_diagnostics(package)

    assert summary["integrity_status"] == "incomplete"
    assert safe_diagnostics_exit_code(summary) == 1


def test_safe_diagnostics_requires_full_reconciliation_package() -> None:
    with pytest.raises(WildberriesSchemaError):
        build_safe_diagnostics([])
