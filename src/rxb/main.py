"""FastAPI-приложение RXB."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from rxb import __version__
from rxb.adapters.wildberries.finance import (
    WildberriesSchemaError,
    analyze_wildberries_payload,
)
from rxb.analyzer import ReportSchemaError, analyze_report
from rxb.config import MAX_UPLOAD_BYTES, MAX_UPLOAD_MB, REVIEW_THRESHOLD
from rxb.demo import build_demo_report, build_wildberries_demo_report
from rxb.exporting import build_xlsx_report
from rxb.parsing import ReportInputError, parse_report

PROJECT_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = PROJECT_ROOT / "web"
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".json"}

app = FastAPI(
    title="RXB — разбор удержаний",
    version=__version__,
    description="Локальный прототип проверки финансовых отчётов.",
)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'self'; object-src 'none'; "
        "frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; "
        "style-src 'self'; script-src 'self'"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


def _safe_filename(filename: str) -> str:
    return re.sub(
        r"[\x00-\x1f]",
        "",
        filename.replace("\\", "/").rsplit("/", maxsplit=1)[-1],
    )


async def _read_upload(request: Request) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"Файл превышает лимит {MAX_UPLOAD_MB} МБ.",
        )

    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Файл превышает лимит {MAX_UPLOAD_MB} МБ.",
            )
    return bytes(content)


def _analyse_content(content: bytes, safe_name: str) -> dict:
    extension = Path(safe_name).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=415,
            detail="Поддерживаются только файлы CSV, XLSX и JSON (ответ финансового API WB).",
        )

    if extension == ".json":
        try:
            payload = json.loads(content.decode("utf-8-sig"))
            result = analyze_wildberries_payload(payload)
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail="JSON должен быть сохранён в кодировке UTF-8.",
            ) from exc
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Некорректный JSON: {exc.msg}.",
            ) from exc
        except WildberriesSchemaError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        result["source"] = {"filename": safe_name, "sheet": None}
        result["demo"] = False
        return result

    try:
        parsed = parse_report(content, safe_name)
        result = analyze_report(parsed, threshold=REVIEW_THRESHOLD)
        result["source"] = {
            "filename": safe_name,
            "sheet": parsed.sheet_name,
        }
        result["demo"] = False
        return result
    except ReportInputError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ReportSchemaError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@app.get("/api/demo")
async def demo() -> dict:
    return build_demo_report()


@app.get("/api/demo/wildberries")
async def wildberries_demo() -> dict:
    return build_wildberries_demo_report()


@app.post("/api/analyze")
async def analyze(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
) -> dict:
    safe_name = _safe_filename(filename)
    content = await _read_upload(request)
    return _analyse_content(content, safe_name)


@app.post("/api/export/xlsx")
async def export_xlsx(
    request: Request,
    filename: str = Query(min_length=1, max_length=255),
) -> Response:
    safe_name = _safe_filename(filename)
    content = await _read_upload(request)
    report = _analyse_content(content, safe_name)
    workbook_bytes = build_xlsx_report(report)
    return Response(
        content=workbook_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="rxb-analysis.xlsx"'},
    )
