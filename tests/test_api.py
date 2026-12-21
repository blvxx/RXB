import json
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

from rxb.main import app

client = TestClient(app)
WB_FIXTURE = Path(__file__).parent / "fixtures" / "wildberries_finance_sample.json"
WB_RECONCILIATION_FIXTURE = (
    Path(__file__).parent / "fixtures" / "wildberries_reconciliation_package.json"
)


def test_health_endpoint_and_security_headers() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_demo_endpoint_returns_synthetic_rows() -> None:
    response = client.get("/api/demo")

    assert response.status_code == 200
    body = response.json()
    assert body["demo"] is True
    assert body["candidate_rows"] > 0
    assert "синтетический" in body["notice"].lower()


def test_wildberries_demo_endpoint_returns_api_shaped_data() -> None:
    response = client.get("/api/demo/wildberries")

    assert response.status_code == 200
    body = response.json()
    assert body["demo"] is True
    assert body["platform"] == "wildberries"
    assert body["candidate_rows"] == 2


def test_upload_csv_returns_candidates() -> None:
    content = (
        "Дата;Тип операции;Описание;Сумма;Номер заказа\n"
        "2026-12-01;Штраф;Штраф за упаковку;-5200;ORD-1\n"
    ).encode()

    response = client.post(
        "/api/analyze",
        params={"filename": "sample.csv"},
        content=content,
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["demo"] is False
    assert body["candidate_rows"] == 1
    assert body["source"]["filename"] == "sample.csv"


def test_upload_xlsx_returns_candidates() -> None:
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    sheet.append(["Тип операции", "Сумма"])
    sheet.append(["Штраф", -6000])
    buffer = BytesIO()
    workbook.save(buffer)

    response = client.post(
        "/api/analyze",
        params={"filename": "sample.xlsx"},
        content=buffer.getvalue(),
        headers={
            "content-type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        },
    )

    assert response.status_code == 200
    assert response.json()["candidate_rows"] == 1


def test_upload_wildberries_json_returns_candidates() -> None:
    content = WB_FIXTURE.read_bytes()
    response = client.post(
        "/api/analyze",
        params={"filename": "wildberries-finance.json"},
        content=content,
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["demo"] is False
    assert body["platform"] == "wildberries"
    assert body["candidate_rows"] == 2
    assert body["candidate_amount_total"] == 6585.35


def test_upload_rejects_malformed_json() -> None:
    response = client.post(
        "/api/analyze",
        params={"filename": "broken.json"},
        content=b"{not-json}",
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 400


def test_upload_rejects_wrong_json_schema() -> None:
    response = client.post(
        "/api/analyze",
        params={"filename": "wrong.json"},
        content=json.dumps({"data": []}).encode(),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422


def test_upload_rejects_xls() -> None:
    response = client.post(
        "/api/analyze",
        params={"filename": "old.xls"},
        content=b"not an excel file",
    )

    assert response.status_code == 415


def test_upload_reports_missing_amount_column() -> None:
    content = "Описание;Дата\nОперация;2026-12-01\n".encode()

    response = client.post(
        "/api/analyze",
        params={"filename": "bad.csv"},
        content=content,
    )

    assert response.status_code == 422


def test_upload_rejects_oversized_body(monkeypatch) -> None:
    monkeypatch.setattr("rxb.main.MAX_UPLOAD_BYTES", 10)
    response = client.post(
        "/api/analyze",
        params={"filename": "large.csv"},
        content=b"12345678901",
    )

    assert response.status_code == 413


def test_upload_sanitizes_path_from_filename() -> None:
    content = "Описание;Сумма\nШтраф;-10\n".encode()
    response = client.post(
        "/api/analyze",
        params={"filename": r"C:\private\sample.csv"},
        content=content,
    )

    assert response.status_code == 200
    assert response.json()["source"]["filename"] == "sample.csv"


def test_upload_wildberries_reconciliation_package_returns_integrity_and_totals() -> None:
    response = client.post(
        "/api/analyze",
        params={"filename": "wildberries-reconciliation.json"},
        content=WB_RECONCILIATION_FIXTURE.read_bytes(),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["integrity"]["status"] == "complete"
    assert body["reconciliation"]["status"] == "matched"
    assert body["reconciliation"]["reports"][0]["report_id"] == "700001"


def test_export_xlsx_returns_downloadable_review_workbook() -> None:
    content = (
        "Дата;Тип операции;Описание;Сумма;Номер заказа\n"
        "2026-12-01;Штраф;Штраф за упаковку;-5200;ORD-1\n"
    ).encode()

    response = client.post(
        "/api/export/xlsx",
        params={"filename": "sample.csv"},
        content=content,
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert response.headers["content-disposition"] == 'attachment; filename="rxb-analysis.xlsx"'

    workbook = load_workbook(BytesIO(response.content))
    assert workbook.sheetnames == ["Итоги", "Строки для проверки", "Сверка WB"]
    assert workbook["Строки для проверки"]["C2"].value == "Штраф · Штраф за упаковку"


def test_export_xlsx_uses_same_file_validation_as_analyze_endpoint() -> None:
    response = client.post(
        "/api/export/xlsx",
        params={"filename": "wrong.json"},
        content=json.dumps({"data": []}).encode(),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 422


def test_export_xlsx_rejects_oversized_body(monkeypatch) -> None:
    monkeypatch.setattr("rxb.main.MAX_UPLOAD_BYTES", 10)
    response = client.post(
        "/api/export/xlsx",
        params={"filename": "large.csv"},
        content=b"12345678901",
    )

    assert response.status_code == 413


def test_export_wildberries_reconciliation_includes_summary_checks() -> None:
    response = client.post(
        "/api/export/xlsx",
        params={"filename": "wildberries-reconciliation.json"},
        content=WB_RECONCILIATION_FIXTURE.read_bytes(),
        headers={"content-type": "application/json"},
    )

    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content))
    reconciliation = workbook["Сверка WB"]
    assert reconciliation["A2"].value == "700001"
    assert reconciliation["B2"].value == "RUB"
    assert reconciliation.max_row > 2
