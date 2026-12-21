import json
from pathlib import Path

import pytest

from rxb.adapters.wildberries.finance import (
    WildberriesSchemaError,
    analyze_wildberries_payload,
)

FIXTURE = Path(__file__).parent / "fixtures" / "wildberries_finance_sample.json"
OFFICIAL_DOCS_FIXTURE = Path(__file__).parent / "fixtures" / "wildberries_official_docs_sample.json"
RECONCILIATION_FIXTURE = (
    Path(__file__).parent / "fixtures" / "wildberries_reconciliation_package.json"
)


def test_wildberries_fixture_flags_penalty_and_deduction_only() -> None:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))

    result = analyze_wildberries_payload(payload)

    assert result["platform"] == "wildberries"
    assert result["report_kind"] == "sales_reports_detailed"
    assert result["rows_total"] == 3
    assert result["candidate_rows"] == 2
    assert result["candidate_amount_total"] == pytest.approx(6585.35)
    assert "wb_penalty_present" in result["items"][0]["flags"]
    assert "wb_deduction_present" in result["items"][1]["flags"]


def test_public_official_docs_sample_is_parsed_without_counting_other_expenses() -> None:
    payload = json.loads(OFFICIAL_DOCS_FIXTURE.read_text(encoding="utf-8"))

    result = analyze_wildberries_payload(payload)

    assert result["rows_total"] == 1
    assert result["candidate_rows"] == 1
    assert result["candidate_amount_total"] == pytest.approx(6585.35)
    assert result["items"][0]["reference"] == "rrdId 990001"
    assert result["items"][0]["currency"] == "RUB"

    serialized = json.dumps(result, ensure_ascii=False)
    for ignored_amount in ("12647.29", "865", "1.349", "14.89"):
        assert ignored_amount not in serialized


def test_normal_sale_and_logistics_are_not_flagged_without_reference_tariff() -> None:
    result = analyze_wildberries_payload(
        [
            {
                "rrdId": 1,
                "docTypeName": "Продажа",
                "sellerOperName": "Продажа",
                "retailAmount": "1200.00",
                "forPay": "800.00",
                "deliveryService": "650.00",
                "acquiringFee": "30.00",
                "penalty": "0",
                "deduction": "0",
            }
        ]
    )

    assert result["candidate_rows"] == 0
    assert result["candidate_amount_total"] == 0


def test_penalty_marker_without_amount_is_still_shown_for_manual_review() -> None:
    result = analyze_wildberries_payload(
        [{"rrdId": 2, "bonusTypeName": "Штраф МП", "penalty": "0"}]
    )

    assert result["candidate_rows"] == 1
    assert "wb_operation_marker" in result["items"][0]["flags"]
    assert result["items"][0]["amount"] == 0


def test_duplicate_rrd_id_is_flagged_and_not_counted_twice() -> None:
    row = {
        "rrdId": 3,
        "bonusTypeName": "Штраф МП",
        "penalty": "100",
        "currency": "RUB",
    }
    result = analyze_wildberries_payload([row, row])

    assert result["candidate_rows"] == 2
    assert "wb_duplicate_rrd_id" in result["items"][1]["flags"]
    assert result["items"][1]["included_in_total"] is False
    assert result["candidate_amount_total"] == 100


def test_malformed_money_value_is_flagged_instead_of_silently_ignored() -> None:
    result = analyze_wildberries_payload(
        [{"rrdId": 4, "docTypeName": "Удержание", "deduction": "not-a-number"}]
    )

    assert result["candidate_rows"] == 1
    assert "wb_unreadable_money" in result["items"][0]["flags"]


@pytest.mark.parametrize("payload", [{}, {"data": []}, "not-json-array", [1]])
def test_invalid_api_shape_is_rejected(payload) -> None:
    with pytest.raises(WildberriesSchemaError):
        analyze_wildberries_payload(payload)


def test_personal_and_unneeded_fields_are_not_echoed_in_results() -> None:
    result = analyze_wildberries_payload(
        [
            {
                "rrdId": 5,
                "penalty": "50",
                "ppvzSupplierName": "Fictional Seller",
                "ppvzSupplierInn": "0000000000",
                "kiz": "SECRET-CODE",
            }
        ]
    )

    serialized = json.dumps(result, ensure_ascii=False)
    assert "Fictional Seller" not in serialized
    assert "SECRET-CODE" not in serialized
    assert "ppvzSupplierInn" not in serialized


def _load_reconciliation_package() -> dict:
    return json.loads(RECONCILIATION_FIXTURE.read_text(encoding="utf-8"))


def test_reconciliation_package_verifies_completeness_and_control_totals() -> None:
    result = analyze_wildberries_payload(_load_reconciliation_package())

    assert result["integrity"]["status"] == "complete"
    assert result["integrity"]["details_final_http_status"] == 204
    assert result["integrity"]["reports_final_http_status"] == 204
    assert result["integrity"]["details_rows_received"] == 2
    assert result["integrity"]["details_rows_unique"] == 2
    assert result["reconciliation"]["status"] == "matched"
    report = result["reconciliation"]["reports"][0]
    assert report["report_id"] == "700001"
    assert report["status"] == "matched"
    assert report["quantity_two_rows_status"] == "checked"
    assert report["quantity_two_rows_count"] == 1
    assert all(
        check["status"] == "match"
        for check in report["checks"]
        if check["field"] != "retailAmountSum"
    )
    retail_check = next(check for check in report["checks"] if check["field"] == "retailAmountSum")
    assert retail_check["status"] == "not_checked"
    assert retail_check["expected"] == pytest.approx(500)
    assert result["candidate_amount_total"] == pytest.approx(8.89)


def test_reconciliation_uses_report_id_and_rrd_id_pair() -> None:
    first = {
        "reportId": 10,
        "rrdId": 77,
        "docTypeName": "Удержание",
        "penalty": "10",
    }
    second = {
        "reportId": 11,
        "rrdId": 77,
        "docTypeName": "Удержание",
        "penalty": "20",
    }

    result = analyze_wildberries_payload([first, second])

    assert result["candidate_amount_total"] == 30
    assert "wb_duplicate_rrd_id" not in result["items"][1]["flags"]


def test_reconciliation_removes_identical_duplicate_rows_before_summing() -> None:
    package = _load_reconciliation_package()
    package["details"].append(package["details"][0].copy())

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "complete"
    assert result["integrity"]["identical_duplicates_removed"] == 1
    assert result["integrity"]["details_rows_unique"] == 2
    assert result["integrity"]["warnings"]
    assert result["candidate_amount_total"] == pytest.approx(8.89)


def test_reconciliation_marks_conflicting_duplicate_pair_incomplete() -> None:
    package = _load_reconciliation_package()
    conflicting = package["details"][0].copy()
    conflicting["penalty"] = "99.00"
    package["details"].append(conflicting)

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "incomplete"
    assert result["integrity"]["conflicting_duplicate_keys"] == 1
    assert result["integrity"]["diagnostics"]["conflicting_duplicate_keys_count"] == 1
    assert result["integrity"]["diagnostics"]["conflicting_duplicate_keys_sample"] == [
        {"report_id": "700001", "rrd_id": "990101"}
    ]
    assert any("reportId=700001, rrdId=990101" in issue for issue in result["integrity"]["issues"])
    assert result["reconciliation"]["status"] == "not_ready"


def test_reconciliation_requires_final_204_for_both_pagination_loops() -> None:
    package = _load_reconciliation_package()
    package["export"]["details_final_http_status"] = 429

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "incomplete"
    assert any("HTTP 204" in issue for issue in result["integrity"]["issues"])
    assert result["reconciliation"]["status"] == "not_ready"


def test_reconciliation_requires_date_range_to_cover_whole_reports() -> None:
    package = _load_reconciliation_package()
    package["export"]["date_from"] = "2026-03-17"

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "incomplete"
    assert any("не покрывает полностью" in issue for issue in result["integrity"]["issues"])


def test_reconciliation_detects_missing_report_details() -> None:
    package = _load_reconciliation_package()
    package["details"] = []

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "incomplete"
    assert result["integrity"]["missing_report_ids"] == ["700001"]
    assert result["integrity"]["diagnostics"]["missing_detail_groups_count"] == 1
    assert result["integrity"]["diagnostics"]["missing_detail_groups_sample"] == [
        {"report_id": "700001", "currency": "RUB"}
    ]
    assert any("reportId=700001, валюта=RUB" in issue for issue in result["integrity"]["issues"])
    assert result["reconciliation"]["reports"][0]["status"] == "partial"




def test_reconciliation_identifies_unexpected_report_and_currency_group() -> None:
    package = _load_reconciliation_package()
    package["details"].append(
        {
            "reportId": "900002",
            "rrdId": "990202",
            "currency": "KZT",
            "docTypeName": "Продажа",
            "forPay": "0.00",
        }
    )

    result = analyze_wildberries_payload(package)

    diagnostics = result["integrity"]["diagnostics"]
    assert result["integrity"]["status"] == "incomplete"
    assert diagnostics["unexpected_detail_groups_count"] == 1
    assert diagnostics["unexpected_detail_groups_sample"] == [
        {"report_id": "900002", "currency": "KZT"}
    ]
    assert any(
        "reportId=900002, валюта=KZT" in issue
        for issue in result["integrity"]["issues"]
    )


def test_reconciliation_reports_uncovered_report_id_and_date_range() -> None:
    package = _load_reconciliation_package()
    package["export"]["date_to"] = "2026-03-20"

    result = analyze_wildberries_payload(package)

    diagnostics = result["integrity"]["diagnostics"]
    assert result["integrity"]["status"] == "incomplete"
    assert diagnostics["uncovered_reports_count"] == 1
    assert diagnostics["uncovered_report_ids_sample"] == ["700001"]
    assert any(
        "отчёт 700001 (2026-03-16 — 2026-03-22)" in issue
        for issue in result["integrity"]["issues"]
    )


def test_reconciliation_detects_a_control_total_mismatch() -> None:
    package = _load_reconciliation_package()
    package["reports"][0]["penaltySum"] = "99.00"

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "complete"
    assert result["reconciliation"]["status"] == "mismatch"
    penalty_check = next(
        check
        for check in result["reconciliation"]["reports"][0]["checks"]
        if check["field"] == "penaltySum"
    )
    assert penalty_check["status"] == "mismatch"
    assert penalty_check["actual"] == pytest.approx(2.35)
    assert penalty_check["expected"] == pytest.approx(99)


def test_reconciliation_does_not_claim_match_when_a_detail_field_was_not_requested() -> None:
    package = _load_reconciliation_package()
    del package["details"][0]["cashbackDiscount"]

    result = analyze_wildberries_payload(package)

    assert result["integrity"]["status"] == "complete"
    assert result["reconciliation"]["status"] == "partial"
    cashback_check = next(
        check
        for check in result["reconciliation"]["reports"][0]["checks"]
        if check["field"] == "cashbackDiscountSum"
    )
    assert cashback_check["status"] == "not_checked"


def test_reconciliation_rejects_malformed_package_metadata() -> None:
    package = _load_reconciliation_package()
    package["export"]["period"] = "monthly"

    with pytest.raises(WildberriesSchemaError):
        analyze_wildberries_payload(package)


def test_reconciliation_marks_quantity_two_count_unchecked_if_any_quantity_is_missing() -> None:
    package = _load_reconciliation_package()
    del package["details"][1]["quantity"]

    result = analyze_wildberries_payload(package)

    report = result["reconciliation"]["reports"][0]
    assert report["quantity_two_rows_status"] == "not_checked"
    assert report["quantity_two_rows_count"] is None


def test_candidate_totals_are_not_combined_across_currencies() -> None:
    result = analyze_wildberries_payload(
        [
            {
                "reportId": 10,
                "rrdId": 1,
                "currency": "RUB",
                "docTypeName": "Удержание",
                "penalty": "10.00",
            },
            {
                "reportId": 11,
                "rrdId": 2,
                "currency": "KZT",
                "docTypeName": "Удержание",
                "penalty": "5.00",
            },
        ]
    )

    assert result["candidate_amount_total"] is None
    assert result["candidate_amount_totals_by_currency"] == {
        "KZT": pytest.approx(5),
        "RUB": pytest.approx(10),
    }
