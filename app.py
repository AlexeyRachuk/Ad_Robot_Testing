from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field


APP_DIR = Path(__file__).resolve().parent
CACHE_DIR = APP_DIR / ".cache"
HISTORY_FILE = CACHE_DIR / "speed_results.json"
STATIC_DIR = APP_DIR / "static"

DOWNLOAD_REQUESTS = 10
MAX_HISTORY_ITEMS = 50
REQUEST_TIMEOUT_SECONDS = 120


EXAMPLES = [
    {
        "label": "Cloudflare generated 1 MB",
        "url": "https://speed.cloudflare.com/__down?bytes=1000000",
    },
    {
        "label": "ThinkBroadband 5 MB test file",
        "url": "https://download.thinkbroadband.com/5MB.zip",
    },
    {
        "label": "OVH 1 MB test file",
        "url": "https://proof.ovh.net/files/1Mb.dat",
    },
    {
        "label": "Cachefly 10 MB test file",
        "url": "https://cachefly.cachefly.net/10mb.test",
    },
]


class MeasureRequest(BaseModel):
    url: str | None = Field(default=None, min_length=8)
    download_url: str | None = Field(default=None, min_length=8)


app = FastAPI(title="Local Internet Speed Meter")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def validate_http_url(value: str, field_name: str) -> str:
    url = value.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be a valid http:// or https:// URL",
        )
    return url


def load_history() -> list[dict[str, Any]]:
    if not HISTORY_FILE.exists():
        return []

    try:
        with HISTORY_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)
    except (json.JSONDecodeError, OSError):
        return []

    if not isinstance(data, list):
        return []

    return [normalize_history_item(item) for item in data if isinstance(item, dict)]


def save_history(items: list[dict[str, Any]]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    normalized_items = [normalize_history_item(item) for item in items]
    with HISTORY_FILE.open("w", encoding="utf-8") as file:
        json.dump(normalized_items[:MAX_HISTORY_ITEMS], file, ensure_ascii=False, indent=2)


def normalize_history_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": item.get("id"),
        "created_at": item.get("created_at"),
        "download_url": item.get("download_url"),
        "download": item.get("download"),
    }


def bytes_to_mb(value: int) -> float:
    return value / (1024 * 1024)


def speed_to_mbps(total_bytes: int, total_seconds: float) -> float:
    if total_seconds <= 0:
        return 0.0
    return bytes_to_mb(total_bytes) / total_seconds


def summarize_measurement(
    timings: list[float],
    total_bytes: int,
    request_count: int,
) -> dict[str, float | int]:
    total_seconds = sum(timings)
    average_seconds = total_seconds / request_count if request_count else 0
    return {
        "requests": request_count,
        "total_bytes": total_bytes,
        "total_mb": round(bytes_to_mb(total_bytes), 2),
        "total_seconds": round(total_seconds, 3),
        "average_seconds": round(average_seconds, 3),
        "average_ms": round(average_seconds * 1000),
        "speed_mbps": round(speed_to_mbps(total_bytes, total_seconds), 2),
    }


async def measure_download(client: httpx.AsyncClient, url: str) -> dict[str, Any]:
    timings: list[float] = []
    total_bytes = 0

    for _ in range(DOWNLOAD_REQUESTS):
        started_at = time.perf_counter()

        async with client.stream(
            "GET",
            url,
            headers={
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
                "User-Agent": "local-speed-meter/1.0",
            },
            follow_redirects=True,
        ) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                total_bytes += len(chunk)

        timings.append(time.perf_counter() - started_at)

    return summarize_measurement(timings, total_bytes, DOWNLOAD_REQUESTS)


def describe_http_error(phase: str, exc: httpx.HTTPStatusError) -> str:
    return f"{phase}: remote server returned HTTP {exc.response.status_code}"


def describe_request_error(phase: str, exc: httpx.RequestError) -> str:
    message = str(exc) or exc.__class__.__name__
    return f"{phase}: request failed: {message}"


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/examples")
async def examples() -> dict[str, list[dict[str, str]]]:
    return {"examples": EXAMPLES}


@app.get("/api/history")
async def history() -> dict[str, list[dict[str, Any]]]:
    return {"items": load_history()[:MAX_HISTORY_ITEMS]}


@app.post("/api/measure")
async def measure(request: MeasureRequest) -> dict[str, Any]:
    source_url = request.url or request.download_url
    if not source_url:
        raise HTTPException(status_code=400, detail="url is required")

    download_url = validate_http_url(source_url, "url")

    timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            download_result = await measure_download(client, download_url)
        except httpx.HTTPStatusError as exc:
            raise HTTPException(
                status_code=502,
                detail=describe_http_error("Download", exc),
            ) from exc
        except httpx.RequestError as exc:
            raise HTTPException(
                status_code=502,
                detail=describe_request_error("Download", exc),
            ) from exc

    result = {
        "id": uuid4().hex,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "download_url": download_url,
        "download": download_result,
    }

    items = [result, *load_history()]
    save_history(items)

    print(
        "Speed test finished: "
        f"speed={download_result['speed_mbps']} MB/s, "
        f"avg={download_result['average_ms']} ms, "
        f"downloaded={download_result['total_mb']} MB, "
        f"url={download_url}",
        flush=True,
    )

    return {"result": result, "history": items[:MAX_HISTORY_ITEMS]}
