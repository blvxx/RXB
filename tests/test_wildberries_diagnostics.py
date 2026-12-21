import json
import subprocess
import sys
from pathlib import Path

import pytest

from rxb.adapters.wildberries.finance import WildberriesSchemaError
from rxb.wildberries_diagnostics import (
    build_safe_diagnostics,
    format_safe_diagnostics,
    safe_diagnostics_exit_code,
)

FIXTURE = Path(__file__).parent / "fixtures" / "wildberries_reconciliation_package.json"
SCRIPT = Path(__file__).parents[1] / "scripts" / "diagnose_wildberries_package.py"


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


def _run_cli(input_file: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--input", str(input_file)],
        cwd=SCRIPT.parents[1],
        capture_output=True,
        text=True,
        check=False,
    )


def test_diagnostics_summary_uses_an_explicit_aggregate_field_allowlist() -> None:
    summary = build_safe_diagnostics(_load_package())

    assert set(summary) == {
        "integrity_status",
        "reconciliation_status",
        "reports_count",
        "details_rows_received",
        "details_rows_unique",
        "reports_pagination_complete",
        "details_pagination_complete",
        "reports_matched",
        "reports_mismatch",
        "reports_partial",
        "checks_matched",
        "checks_mismatch",
        "checks_not_checked",
        "quantity_rows_checked",
        "quantity_rows_not_checked",
        "identical_duplicates_removed",
        "conflicting_duplicate_keys",
        "missing_detail_groups",
        "unexpected_detail_groups",
        "currency_mismatch_groups",
        "uncovered_reports",
        "issues_count",
        "warnings_count",
        "retail_amount_sum_not_checked",
    }


def test_cli_prints_only_sanitized_summary_for_valid_package() -> None:
    result = _run_cli(FIXTURE)

    assert result.returncode == 0
    assert "Полнота выгрузки: полная" in result.stdout
    assert "контрольные суммы совпали" in result.stdout
    for private_value in ("700001", "990101", "RUB", "2026-03-16", "2.35"):
        assert private_value not in result.stdout
    assert result.stderr == ""


def test_cli_returns_one_for_incomplete_package(tmp_path: Path) -> None:
    package = _load_package()
    package["export"]["details_final_http_status"] = 429
    package_path = tmp_path / "incomplete-package.json"
    package_path.write_text(json.dumps(package), encoding="utf-8")

    result = _run_cli(package_path)

    assert result.returncode == 1
    assert "требует дополнительной проверки" in result.stdout
    assert "не подтверждена" in result.stdout


@pytest.mark.parametrize("file_content", ["{invalid json", ""])
def test_cli_returns_two_without_echoing_file_contents(tmp_path: Path, file_content: str) -> None:
    package_path = tmp_path / "broken-package.json"
    package_path.write_text(file_content, encoding="utf-8")

    result = _run_cli(package_path)

    assert result.returncode == 2
    assert result.stdout == ""
    assert "Ошибка:" in result.stderr
    if file_content:
        assert file_content not in result.stderr
