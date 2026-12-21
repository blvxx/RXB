import json
from pathlib import Path

import pytest

from rxb.adapters.wildberries.finance import (
    WildberriesSchemaError,
    analyze_wildberries_payload,
)

FIXTURE = Path(__file__).parent / "fixtures" / "wildberries_finance_sample.json"
OFFICIAL_DOCS_FIXTURE = (
    Path(__file__).parent / "fixtures" / "wildberries_official_docs_sample.json"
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
