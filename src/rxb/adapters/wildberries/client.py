"""Локальный клиент официальных методов финансовых отчётов WB.

Токен передаётся только в заголовке Authorization и никогда не сохраняется.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from decimal import Decimal
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_BASE = "https://finance-api.wildberries.ru"
REPORTS_URL = API_BASE + "/api/finance/v1/sales-reports/list"
DETAILS_URL = API_BASE + "/api/finance/v1/sales-reports/detailed"
REPORTS_LIMIT = 1_000
DETAILS_LIMIT = 100_000
MAX_DETAILS_RECORDS = 100_000
MAX_REPORT_RECORDS = 100_000

DETAIL_FIELDS = [
    "rrdId",
    "reportId",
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
]


class WildberriesAPIError(RuntimeError):
    """Ошибка получения данных из WB API."""


class WildberriesFinanceClient:
    """Минимальный клиент для полного списка отчётов и детализации за период."""

    def __init__(
        self,
        token: str,
        *,
        min_interval_seconds: float = 65,
        timeout_seconds: int = 90,
        max_rate_limit_retries: int = 5,
        opener: Callable[..., Any] | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        on_wait: Callable[[float], None] | None = None,
        on_page: Callable[[str, int, int, int], None] | None = None,
    ) -> None:
        if not token or not token.strip():
            raise ValueError("Токен WB Finance не задан.")
        if min_interval_seconds < 0:
            raise ValueError("Интервал запросов не может быть отрицательным.")
        self._token = token.strip()
        self._interval = min_interval_seconds
        self._timeout = timeout_seconds
        self._max_rate_limit_retries = max_rate_limit_retries
        self._opener = opener or urlopen
        self._sleep = sleeper
        self._clock = clock
        self._last_request_at: float | None = None
        self._on_wait = on_wait
        self._on_page = on_page

    def _wait_before_request(self, forced_wait: float = 0) -> None:
        wait_seconds = forced_wait
        if self._last_request_at is not None:
            elapsed = self._clock() - self._last_request_at
            wait_seconds = max(wait_seconds, self._interval - elapsed, 0)
        if wait_seconds > 0:
            if self._on_wait:
                self._on_wait(wait_seconds)
            self._sleep(wait_seconds)
        self._last_request_at = self._clock()

    def _post(self, url: str, body: dict[str, Any]) -> tuple[int, list[dict[str, Any]]]:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = Request(
            url,
            data=payload,
            headers={
                "Authorization": self._token,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "RXB-local-export/0.1",
            },
            method="POST",
        )

        for attempt in range(self._max_rate_limit_retries + 1):
            self._wait_before_request()
            try:
                with self._opener(request, timeout=self._timeout) as response:
                    status = response.getcode()
                    raw = response.read()
            except HTTPError as exc:
                if exc.code == 429 and attempt < self._max_rate_limit_retries:
                    retry_header = exc.headers.get("X-Ratelimit-Retry", "")
                    try:
                        retry_seconds = max(float(retry_header), self._interval)
                    except (TypeError, ValueError):
                        retry_seconds = self._interval
                    self._last_request_at = None
                    if self._on_wait:
                        self._on_wait(retry_seconds)
                    self._sleep(retry_seconds)
                    continue
                raise WildberriesAPIError(
                    f"WB API вернул HTTP {exc.code}. "
                    "Проверьте токен, параметры запроса и лимит запросов."
                ) from None
            except (TimeoutError, URLError, OSError):
                raise WildberriesAPIError(
                    "Не удалось связаться с WB API. Проверьте подключение и повторите запрос."
                ) from None

            if status == 204:
                return status, []
            if status != 200:
                raise WildberriesAPIError(f"WB API вернул неожиданный HTTP {status}.")
            try:
                decoded = json.loads(raw.decode("utf-8-sig"), parse_float=Decimal)
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise WildberriesAPIError(
                    "WB API вернул ответ, который не удалось прочитать как JSON."
                ) from None
            if not isinstance(decoded, list) or any(not isinstance(row, dict) for row in decoded):
                raise WildberriesAPIError("WB API вернул ответ не в формате массива объектов.")
            return status, decoded

        raise WildberriesAPIError("WB API несколько раз вернул HTTP 429. Выгрузка остановлена.")

    def fetch_reports(
        self,
        date_from: str,
        date_to: str,
        period: str,
        *,
        limit: int = REPORTS_LIMIT,
    ) -> tuple[list[dict[str, Any]], int, int]:
        """Загрузить все страницы списка отчётов до финального HTTP 204."""

        reports: list[dict[str, Any]] = []
        offset = 0
        pages = 0
        seen_page_signatures: set[tuple[str, ...]] = set()
        while True:
            status, rows = self._post(
                REPORTS_URL,
                {
                    "dateFrom": date_from,
                    "dateTo": date_to,
                    "limit": limit,
                    "offset": offset,
                    "period": period,
                },
            )
            pages += 1
            if self._on_page:
                self._on_page("Список отчётов", pages, status, len(rows))
            if status == 204:
                return reports, status, pages
            if not rows:
                raise WildberriesAPIError(
                    "WB API вернул HTTP 200 с пустым списком отчётов вместо HTTP 204. "
                    "Для безопасности выгрузка остановлена."
                )
            if len(rows) > limit:
                raise WildberriesAPIError("WB API вернул больше строк, чем задано в limit.")
            if len(reports) + len(rows) > MAX_REPORT_RECORDS:
                raise WildberriesAPIError(
                    f"В списке больше {MAX_REPORT_RECORDS} отчётов. "
                    "Разделите диапазон на меньшие интервалы."
                )
            page_signature = tuple(str(row.get("reportId", "")) for row in rows)
            if page_signature in seen_page_signatures:
                raise WildberriesAPIError(
                    "WB API повторил страницу списка отчётов. Пагинация остановлена."
                )
            seen_page_signatures.add(page_signature)
            reports.extend(rows)
            offset += len(rows)

    def fetch_details(
        self,
        date_from: str,
        date_to: str,
        period: str,
        *,
        limit: int = DETAILS_LIMIT,
    ) -> tuple[list[dict[str, Any]], int, int]:
        """Загрузить все страницы детализации, используя rrdId последней строки."""

        details: list[dict[str, Any]] = []
        cursor = 0
        seen_cursors: set[int] = set()
        pages = 0
        while True:
            status, rows = self._post(
                DETAILS_URL,
                {
                    "dateFrom": date_from,
                    "dateTo": date_to,
                    "period": period,
                    "limit": limit,
                    "rrdId": cursor,
                    "fields": DETAIL_FIELDS,
                },
            )
            pages += 1
            if self._on_page:
                self._on_page("Детализация", pages, status, len(rows))
            if status == 204:
                return details, status, pages
            if not rows:
                raise WildberriesAPIError(
                    "WB API вернул HTTP 200 с пустой страницей детализации вместо HTTP 204. "
                    "Для безопасности выгрузка остановлена."
                )
            if len(rows) > limit:
                raise WildberriesAPIError("WB API вернул больше строк, чем задано в limit.")
            if len(details) + len(rows) > MAX_DETAILS_RECORDS:
                raise WildberriesAPIError(
                    f"Выгрузка превысила лимит RXB {MAX_DETAILS_RECORDS} строк. "
                    "Разделите период на меньшие интервалы."
                )

            last_rrd_id = rows[-1].get("rrdId")
            if isinstance(last_rrd_id, bool) or not str(last_rrd_id or "").isdigit():
                raise WildberriesAPIError(
                    "В последней строке страницы отсутствует корректный rrdId. "
                    "Продолжать пагинацию небезопасно."
                )
            next_cursor = int(last_rrd_id)
            if next_cursor == cursor or next_cursor in seen_cursors:
                raise WildberriesAPIError(
                    "WB API повторил rrdId курсор страницы. Пагинация остановлена, "
                    "чтобы не зациклить запросы."
                )

            seen_cursors.add(next_cursor)
            details.extend(rows)
            cursor = next_cursor
