"""Milestone 5: the public copy of the site (CHESS_LAB_PUBLIC=1), reached through a Cloudflare tunnel.

Strangers share what is public anyway: Chess.com and Lichess games and the engine reviews of them. What a visitor does
(PGN imports, bookmarks, practice) belongs to that browser alone, known by a random cookie whose hash is the profile.
The owner's actions do not exist here, every costly request is limited per visitor and per address, and the data of
a browser that has not come back for 30 days is removed.
"""
from __future__ import annotations

from collections import defaultdict, deque
import hashlib
import math
import re
import secrets
import threading
import time

from sqlalchemy import delete, exists, select
from sqlalchemy.dialects.sqlite import insert

from .db.models import Game, SavedMove, TrainingItem, Visitor, VisitorGame
from .errors import AppError

COOKIE = "ccc_v"
TOKEN = re.compile(r"[A-Za-z0-9_-]{32}")
LOOPBACK = ("127.0.0.1", "::1", "localhost")
DAY = 86400
KEEP_DAYS = 30
PER_ADDRESS = 3  # an address may carry several visitors (a family, a school), each with the visitor limit
# (requests, seconds) per visitor. Reviews and tools also wait in the shared queues, which have their own limits.
RULES = {"request": (900, 600), "import": (40, 3600), "review": (20, 3600), "tool": (60, 3600), "practice": (150, 3600), "save": (120, 3600)}
# The owner's actions: deleting shared data, the Mac's settings, the full export and the AI guide.
OWNER_ONLY = [(m, re.compile(p)) for m, p in [("DELETE", r"/api/v1/players/[^/]+"), ("GET", r"/api/v1/resources"), ("GET", r"/api/v1/export"),
                                              ("DELETE", r"/api/v1/analyses/[^/]+"), (None, r"/api/v1/coach(/.*)?")]]
PRESETS = ("quick", "standard")


def refused() -> AppError:
    return AppError("NOT_ON_PUBLIC_SITE", 403, "This is not available on the public site")


def owner_only(method: str, path: str) -> bool:
    method = "GET" if method == "HEAD" else method  # whatever the framework answers for HEAD
    return any((m is None or m == method) and p.fullmatch(path) for m, p in OWNER_ONLY)


def profile(token: str) -> str:
    """What the database keeps: a hash, so a copy of the database cannot be used to act as a visitor."""
    return "v" + hashlib.sha256(token.encode()).hexdigest()[:31]


def token(cookie: str | None) -> tuple[str, bool]:
    """The visitor's token and whether it is new."""
    if cookie and TOKEN.fullmatch(cookie):
        return cookie, False
    return secrets.token_urlsafe(24), True


def address(peer: str | None, headers) -> str:
    """Cloudflare's header is believed only when the request came through the tunnel on this computer."""
    peer = peer or ""
    if peer in LOOPBACK and (given := headers.get("cf-connecting-ip", "").strip()):
        return given[:64]
    return peer


class Limits:
    """Sliding windows in memory, per visitor and per address. A restart forgets them, which only ever allows more."""

    def __init__(self):
        self.rules = dict(RULES)
        self._hits: dict[tuple, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._calls = 0

    def take(self, kind: str, visitor: str, place: str) -> None:
        count, window = self.rules[kind]
        now = time.monotonic()
        keys = [((kind, "v", visitor), count), ((kind, "a", place), count * PER_ADDRESS)]
        with self._lock:
            wait = 0.0
            for key, limit in keys:
                hits = self._hits[key]
                while hits and hits[0] <= now - window:
                    hits.popleft()
                if len(hits) >= limit:
                    wait = max(wait, hits[0] + window - now)
            if wait:
                raise AppError("TOO_MANY_REQUESTS", 429, "Too many requests. Try again a little later", True, retryAfter=max(1, math.ceil(wait)))
            for key, _ in keys:
                self._hits[key].append(now)
            self._calls += 1
            if self._calls % 2000 == 0:
                for key in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.rules[k[0]][1]]:
                    del self._hits[key]


class Owners:
    """Which visitor started a review or a tool run, so only they may cancel it. Lost on restart, like the runs."""

    def __init__(self):
        self._runs: dict[str, str] = {}
        self._lock = threading.Lock()

    def add(self, run_id: str, visitor: str) -> None:
        with self._lock:
            self._runs.setdefault(run_id, visitor)
            if len(self._runs) > 20000:
                for key in list(self._runs)[:10000]:
                    del self._runs[key]

    def of(self, visitor: str) -> list[str]:
        with self._lock:
            return [r for r, v in self._runs.items() if v == visitor]

    def check(self, run_id: str, visitor: str) -> None:
        with self._lock:
            if self._runs.get(run_id) != visitor:
                raise AppError("NOT_YOURS", 403, "Only the visitor who started it can cancel it")


class Seen:
    """Writes the visitor's last visit at most once an hour."""

    def __init__(self, factory):
        self._factory, self._written, self._lock = factory, {}, threading.Lock()

    def touch(self, visitor: str) -> None:
        now = time.monotonic()
        with self._lock:
            if now - self._written.get(visitor, -3600) < 3600:
                return
            self._written[visitor] = now
            if len(self._written) > 50000:
                self._written.clear()
        moment = int(time.time())
        with self._factory.begin() as db:
            db.execute(insert(Visitor).values(profile=visitor, first_seen=moment, last_seen=moment)
                       .on_conflict_do_update(index_elements=[Visitor.profile], set_=dict(last_seen=moment)))


def forget(factory, now: int | None = None, days: int = KEEP_DAYS) -> int:
    """Removes the data of visitors not seen for `days`, and PGN games no visitor keeps. Returns how many visitors went."""
    cutoff = (now or int(time.time())) - days * DAY
    with factory.begin() as db:
        gone = list(db.scalars(select(Visitor.profile).where(Visitor.last_seen < cutoff)))
        for start in range(0, len(gone), 500):
            part = gone[start:start + 500]
            for model in (SavedMove, TrainingItem, VisitorGame, Visitor):
                db.execute(delete(model).where(model.profile.in_(part)))
        db.execute(delete(Game).where(Game.source == "pgn", ~exists(select(VisitorGame.game_id).where(VisitorGame.game_id == Game.id))))
    return len(gone)


class Forgetter:
    """Runs `forget` at start and every six hours."""

    def __init__(self, factory, every: float = 6 * 3600):
        self._factory, self._every, self._stop = factory, every, threading.Event()
        self._thread = threading.Thread(target=self._loop, name="forget-visitors", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _loop(self) -> None:
        import logging
        while True:
            try:
                forget(self._factory)
            except Exception as error:  # the next round tries again
                logging.getLogger("chess_lab").warning("visitor data was not cleaned: %s", type(error).__name__)
            if self._stop.wait(self._every):
                return
