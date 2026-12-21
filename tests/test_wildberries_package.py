from decimal import Decimal

import pytest

from rxb.adapters.wildberries.package import (
    WildberriesPackageError,
    build_reconciliation_package,
)


def test_package_builder_preserves_64_bit_ids_and_filters_personal_fields() -> None:
    reports = [
        {
            "reportId": 9223372036854775807,
            "dateFrom": "2026-03-16",
            "dateTo": "2026-03-22",
            "reportType": 1,
            "currency": "RUB",
            "forPaySum": Decimal("376.99"),
            "bankPaymentSum": Decimal("249.82"),
            "ppvzSupplierName": "Do not copy",
            "ppvzSupplierInn": "0000000000",
        }
    ]
    details = [
        {
            "reportId": 9223372036854775807,
            "rrdId": 9223372036854775806,
            "currency": "RUB",
            "docTypeName": "Продажа",
            "quantity": Decimal("2"),
            "forPay": Decimal("376.99"),
            "srid": "PRIVATE-SRID",
            "kiz": "PRIVATE-CODE",
            "ppvzSupplierName": "Do not copy",
        }
    ]

    package = build_reconciliation_package(
        [reports],
        [details],
        date_from="2026-03-16",
        date_to="2026-03-22",
        period="weekly",
        reports_final_http_status=204,
        details_final_http_status=204,
    )

    assert package["reports"][0]["reportId"] == "9223372036854775807"
    assert package["details"][0]["rrdId"] == "9223372036854775806"
    assert package["reports"][0]["forPaySum"] == "376.99"
    assert package["details"][0]["quantity"] == "2"
    assert "ppvzSupplierName" not in package["reports"][0]
    assert "ppvzSupplierInn" not in package["reports"][0]
    assert "kiz" not in package["details"][0]
    assert "srid" not in package["details"][0]
    assert package["export"]["reports_final_http_status"] == 204
    assert package["export"]["details_final_http_status"] == 204


def test_package_builder_rejects_missing_cursor_or_report_id() -> None:
    reports = [
        {
            "reportId": 1,
            "dateFrom": "2026-03-16",
            "dateTo": "2026-03-22",
            "currency": "RUB",
        }
    ]

    with pytest.raises(WildberriesPackageError, match="rrdId"):
        build_reconciliation_package(
            [reports],
            [[{"reportId": 1, "currency": "RUB"}]],
            date_from="2026-03-16",
            date_to="2026-03-22",
            period="weekly",
            reports_final_http_status=204,
            details_final_http_status=204,
        )


def test_package_builder_rejects_empty_report_list_and_invalid_period() -> None:
    with pytest.raises(WildberriesPackageError, match="пуст"):
        build_reconciliation_package(
            [[]],
            [[]],
            date_from="2026-03-16",
            date_to="2026-03-22",
            period="weekly",
            reports_final_http_status=204,
            details_final_http_status=204,
        )

    with pytest.raises(WildberriesPackageError, match="period"):
        build_reconciliation_package(
            [
                {
                    "reportId": 1,
                    "dateFrom": "2026-03-16",
                    "dateTo": "2026-03-22",
                    "currency": "RUB",
                }
            ],
            [[]],
            date_from="2026-03-16",
            date_to="2026-03-22",
            period="monthly",
            reports_final_http_status=204,
            details_final_http_status=204,
        )
