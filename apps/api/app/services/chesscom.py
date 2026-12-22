"""Read-only client for the public Chess.com API. One request at a time, only allowlisted URLs."""
from __future__ import annotations

from dataclasses import dataclass
from email.utils import parsedate_to_datetime
import json
import random
import re
import threading
import time
from urllib.parse import urlsplit

import httpx

from ..errors import AppError
from ..settings import VERSION, settings

USERNAME = re.compile(r"[a-z0-9_-]{2,30}")
MONTH = re.compile(r"(20\d\d)-(0[1-9]|1[0-2])")
ATTEMPTS, MAX_WAIT, MAX_BYTES = 3, 10.0, 64 * 1024 * 1024


@dataclass
class Reply:
    data: dict | None        # None: not modified
    etag: str | None
    last_modified: str | None
    max_age: int


def username(value: str) -> str:
    name = value.strip().casefold()
    if not USERNAME.fullmatch(name):
        raise AppError("INVALID_USERNAME", 422, "A Chess.com username has 2 to 30 letters, digits, - or _")
    return name


def month_of(url: str, name: str) -> str | None:
    """Archive URLs come from the API, but only their month is used. Our own code builds the request."""
    parts = urlsplit(url)
    match = re.fullmatch(rf"/pub/player/{re.escape(name)}/games/(20\d\d)/(0[1-9]|1[0-2])", parts.path.casefold())
    return f"{match[1]}-{match[2]}" if parts.scheme == "https" and parts.netloc == "api.chess.com" and match else None


class Client:
    def __init__(self, transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        contact = settings().contact
        self._sleep, self._lock = sleep, threading.Lock()
        self._http = httpx.Client(base_url=settings().chesscom, transport=transport, timeout=httpx.Timeout(20, connect=8), follow_redirects=False,
                                  headers={"User-Agent": f"ChessPositionLab/{VERSION} (local personal use{'; ' + contact if contact else ''})", "Accept": "application/json"})

    def close(self) -> None:
        self._http.close()

    def profile(self, name: str) -> Reply:
        return self._get(f"/pub/player/{name}")

    def archives(self, name: str, etag: str | None = None, modified: str | None = None) -> Reply:
        return self._get(f"/pub/player/{name}/games/archives", etag, modified)

    def month(self, name: str, month: str, etag: str | None = None, modified: str | None = None) -> Reply:
        if not MONTH.fullmatch(month):
            raise AppError("INVALID_MONTH", 422, "Months look like 2026-12")
        return self._get(f"/pub/player/{name}/games/{month.replace('-', '/')}", etag, modified)

    def _get(self, path: str, etag: str | None = None, modified: str | None = None) -> Reply:
        headers = {k: v for k, v in (("If-None-Match", etag), ("If-Modified-Since", modified)) if v}
        if not self._lock.acquire(timeout=60):
            raise AppError("BUSY", 503, "Another download is still running", True)
        try:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    with self._http.stream("GET", path, headers=headers) as response:
                        body = self._read(response)
                except httpx.HTTPError as error:
                    if attempt == ATTEMPTS:
                        raise AppError("OFFLINE", 503, "Chess.com cannot be reached. Downloaded games still work", True) from error
                    self._sleep(self._pause(attempt))
                    continue
                if response.status_code == 429 or response.status_code >= 500:
                    wait = self._retry_after(response)
                    if attempt == ATTEMPTS or (wait or 0) > MAX_WAIT:
                        if response.status_code == 429:
                            raise AppError("RATE_LIMITED", 429, "Chess.com asks for a pause", True, retryAfter=round(wait or 60))
                        raise AppError("PROVIDER_ERROR", 502, "Chess.com has a problem right now", True, upstreamStatus=response.status_code)
                    self._sleep(wait if wait is not None else self._pause(attempt))
                    continue
                return self._reply(response, body)
        finally:
            self._lock.release()
        raise AssertionError("unreachable")

    @staticmethod
    def _read(response: httpx.Response) -> bytes:
        parts, size = [], 0
        for part in response.iter_bytes():
            size += len(part)
            if size > MAX_BYTES:
                raise AppError("PROVIDER_ERROR", 502, "The answer from Chess.com is too large")
            parts.append(part)
        return b"".join(parts)

    @staticmethod
    def _pause(attempt: int) -> float:
        return min(MAX_WAIT, 2 ** (attempt - 1) * random.uniform(.5, 1.5))

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        value = response.headers.get("Retry-After", "")
        if value.isascii() and value.isdigit():  # isdigit() alone accepts "²", which float() refuses
            return float(value)
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _reply(response: httpx.Response, body: bytes) -> Reply:
        age = re.search(r"max-age=(\d+)", response.headers.get("Cache-Control", ""))
        meta = (response.headers.get("ETag"), response.headers.get("Last-Modified"), min(int(age[1]), 86400) if age else 0)
        if response.status_code == 304:
            return Reply(None, *meta)
        if response.status_code in (404, 410):
            raise AppError("PLAYER_NOT_FOUND", 404, "Chess.com does not know this player or month")
        if response.status_code != 200:
            raise AppError("PROVIDER_ERROR", 502, "Chess.com gave an unexpected answer", upstreamStatus=response.status_code)
        try:
            data = json.loads(body)
        except ValueError as error:
            raise AppError("PROVIDER_ERROR", 502, "Chess.com gave an unreadable answer", True) from error
        if not isinstance(data, dict):
            raise AppError("PROVIDER_ERROR", 502, "Chess.com gave an unexpected answer")
        return Reply(data, *meta)
