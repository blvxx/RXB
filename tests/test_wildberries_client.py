import json
from io import BytesIO
from urllib.error import HTTPError

import pytest

from rxb.adapters.wildberries.client import (
    WildberriesAPIError,
    WildberriesFinanceClient,
)


class FakeResponse:
    def __init__(self, status: int, payload: object = None) -> None:
        self.status = status
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def getcode(self) -> int:
        return self.status

    def read(self) -> bytes:
        if self.payload is None:
            return b""
        return json.dumps(self.payload).encode("utf-8")


class FakeOpener:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request, timeout=0):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


def test_client_paginates_report_list_by_offset_and_details_by_rrd_id() -> None:
    report = {
        "reportId": 9223372036854775807,
        "dateFrom": "2026-03-16",
        "dateTo": "2026-03-22",
        "reportType": 1,
        "currency": "RUB",
    }
    details_page_one = [
        {"reportId": 9, "rrdId": 101, "currency": "RUB"},
        {"reportId": 9, "rrdId": 205, "currency": "RUB"},
    ]
    details_page_two = [
        {"reportId": 9, "rrdId": 999, "currency": "RUB"},
    ]
    opener = FakeOpener(
        [
            FakeResponse(200, [report]),
            FakeResponse(204),
            FakeResponse(200, details_page_one),
            FakeResponse(200, details_page_two),
            FakeResponse(204),
        ]
    )
    client = WildberriesFinanceClient(
        "test-token",
        min_interval_seconds=0,
        opener=opener,
        sleeper=lambda _seconds: None,
    )

    reports, reports_status, reports_pages = client.fetch_reports(
        "2026-03-16", "2026-03-22", "weekly", limit=1
    )
    details, details_status, details_pages = client.fetch_details(
        "2026-03-16", "2026-03-22", "weekly", limit=2
    )

    assert reports == [report]
    assert reports_status == 204
    assert reports_pages == 2
    assert len(details) == 3
    assert details_status == 204
    assert details_pages == 3

    report_page_two = json.loads(opener.requests[1].data)
    assert report_page_two["offset"] == 1
    assert report_page_two["period"] == "weekly"

    detail_page_one = json.loads(opener.requests[2].data)
    detail_page_two = json.loads(opener.requests[3].data)
    assert detail_page_one["rrdId"] == 0
    assert detail_page_two["rrdId"] == 205
    assert "rrdId" in detail_page_two["fields"]
    assert "reportId" in detail_page_two["fields"]
    assert opener.requests[0].get_header("Authorization") == "test-token"


def test_client_stops_if_rrd_id_cursor_repeats() -> None:
    rows = [{"reportId": 1, "rrdId": 50, "currency": "RUB"}]
    opener = FakeOpener([FakeResponse(200, rows), FakeResponse(200, rows)])
    client = WildberriesFinanceClient(
        "test-token",
        min_interval_seconds=0,
        opener=opener,
        sleeper=lambda _seconds: None,
    )

    with pytest.raises(WildberriesAPIError, match="повторил rrdId"):
        client.fetch_details("2026-03-16", "2026-03-22", "weekly", limit=10)


def test_client_does_not_treat_empty_http_200_as_end_of_pagination() -> None:
    opener = FakeOpener([FakeResponse(200, [])])
    client = WildberriesFinanceClient(
        "test-token",
        min_interval_seconds=0,
        opener=opener,
        sleeper=lambda _seconds: None,
    )

    with pytest.raises(WildberriesAPIError, match="пустой список"):
        client.fetch_reports("2026-03-16", "2026-03-22", "weekly")


def test_client_retries_http_429_using_wb_retry_header() -> None:
    headers = {"X-Ratelimit-Retry": "7"}
    rate_limited = HTTPError(
        "https://finance-api.wildberries.ru",
        429,
        "Too Many Requests",
        headers,
        BytesIO(b""),
    )
    opener = FakeOpener([rate_limited, FakeResponse(204)])
    waits: list[float] = []
    client = WildberriesFinanceClient(
        "test-token",
        min_interval_seconds=0,
        opener=opener,
        sleeper=waits.append,
    )

    status, rows = client._post(
        "https://finance-api.wildberries.ru/test",
        {"rrdId": 0},
    )

    assert status == 204
    assert rows == []
    assert waits == [7.0]
    assert len(opener.requests) == 2



def test_client_stops_if_report_list_page_repeats() -> None:
    report = {
        "reportId": 10,
        "dateFrom": "2026-03-16",
        "dateTo": "2026-03-22",
        "currency": "RUB",
    }
    opener = FakeOpener([FakeResponse(200, [report]), FakeResponse(200, [report])])
    client = WildberriesFinanceClient(
        "test-token",
        min_interval_seconds=0,
        opener=opener,
        sleeper=lambda _seconds: None,
    )

    with pytest.raises(WildberriesAPIError, match="повторил страницу"):
        client.fetch_reports("2026-03-16", "2026-03-22", "weekly", limit=1)
