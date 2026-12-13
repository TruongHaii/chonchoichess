"""Read-only client for the public Lichess API. One request at a time, as Lichess asks, and a full minute of rest after a 429.

Lichess lists no months. A month here means the games that were created in it, which is the only period the API can filter by.
"""
from __future__ import annotations

import calendar
import json
import random
import re
import threading
import time

import httpx

from ..errors import AppError
from ..settings import VERSION, settings
from .chesscom import MONTH, Reply

USERNAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,28}[a-z0-9]")
ATTEMPTS, MAX_WAIT, MAX_BYTES, REST = 3, 10.0, 64 * 1024 * 1024, 60


def username(value: str) -> str:
    name = value.strip().casefold()
    if not USERNAME.fullmatch(name):
        raise AppError("INVALID_USERNAME", 422, "A Lichess username has 2 to 30 letters, digits, - or _")
    return name


def bounds(month: str) -> tuple[int, int]:
    """The first and the first moment after a UTC month, in milliseconds as the API wants them."""
    year, number = map(int, month.split("-"))
    first = calendar.timegm((year, number, 1, 0, 0, 0))
    return first * 1000, calendar.timegm((year + number // 12, number % 12 + 1, 1, 0, 0, 0)) * 1000


class Client:
    def __init__(self, transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        contact = settings().contact
        self._sleep, self._lock, self._resting = sleep, threading.Lock(), 0.0
        self._http = httpx.Client(base_url=settings().lichess, transport=transport, timeout=httpx.Timeout(60, connect=8), follow_redirects=False,
                                  headers={"User-Agent": f"ChessPositionLab/{VERSION} (local personal use{'; ' + contact if contact else ''})"})

    def close(self) -> None:
        self._http.close()

    def profile(self, name: str) -> Reply:
        data = self._get(f"/api/user/{name}", {}, "application/json")
        try:
            found = json.loads(data)
        except ValueError as error:
            raise AppError("PROVIDER_ERROR", 502, "Lichess gave an unreadable answer", True, site="Lichess") from error
        if not isinstance(found, dict) or str(found.get("id", "")).casefold() != name:
            raise AppError("PROVIDER_ERROR", 502, "Lichess gave an unexpected answer", site="Lichess")
        return Reply(found, None, None, 3600)

    def month(self, name: str, month: str) -> Reply:
        """Finished games created in a UTC month, as one list."""
        if not MONTH.fullmatch(month):
            raise AppError("INVALID_MONTH", 422, "Months look like 2026-12")
        since, until = bounds(month)
        query = dict(since=since, until=until - 1, pgnInJson="true", clocks="true", evals="false", opening="false", moves="true", tags="true", finished="true")
        lines = self._get(f"/api/games/user/{name}", query, "application/x-ndjson").splitlines()
        try:
            items = [json.loads(line) for line in lines if line.strip()]
        except ValueError as error:
            raise AppError("PROVIDER_ERROR", 502, "Lichess gave an unreadable answer", True, site="Lichess") from error
        return Reply(dict(games=items), None, None, 0)

    def _get(self, path: str, query: dict, accept: str) -> bytes:
        if not self._lock.acquire(timeout=120):
            raise AppError("BUSY", 503, "Another download is still running", True)
        try:
            if (left := self._resting - time.monotonic()) > 0:
                raise AppError("RATE_LIMITED", 429, "Lichess asks for a pause", True, retryAfter=round(left) or 1, site="Lichess")
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    with self._http.stream("GET", path, params=query, headers={"Accept": accept}) as response:
                        body = self._read(response)
                except httpx.HTTPError as error:
                    if attempt == ATTEMPTS:
                        raise AppError("OFFLINE", 503, "Lichess cannot be reached. Downloaded games still work", True, site="Lichess") from error
                    self._sleep(self._pause(attempt))
                    continue
                if response.status_code == 429:  # Lichess asks for a whole minute, and for no retry in between
                    self._resting = time.monotonic() + REST
                    raise AppError("RATE_LIMITED", 429, "Lichess asks for a pause", True, retryAfter=REST, site="Lichess")
                if response.status_code >= 500:
                    if attempt == ATTEMPTS:
                        raise AppError("PROVIDER_ERROR", 502, "Lichess has a problem right now", True, upstreamStatus=response.status_code, site="Lichess")
                    self._sleep(self._pause(attempt))
                    continue
                if response.status_code == 404:
                    raise AppError("PLAYER_NOT_FOUND", 404, "Lichess does not know this player", site="Lichess")
                if response.status_code != 200:
                    raise AppError("PROVIDER_ERROR", 502, "Lichess gave an unexpected answer", upstreamStatus=response.status_code, site="Lichess")
                return body
        finally:
            self._lock.release()
        raise AssertionError("unreachable")

    @staticmethod
    def _read(response: httpx.Response) -> bytes:
        parts, size = [], 0
        for part in response.iter_bytes():
            size += len(part)
            if size > MAX_BYTES:
                raise AppError("PROVIDER_ERROR", 502, "The answer from Lichess is too large", site="Lichess")
            parts.append(part)
        return b"".join(parts)

    @staticmethod
    def _pause(attempt: int) -> float:
        return min(MAX_WAIT, 2 ** (attempt - 1) * random.uniform(.5, 1.5))
