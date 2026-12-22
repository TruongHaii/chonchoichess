"""Days of the user's own calendar, the filters of the history, and what is known about each month.

Chess.com sorts games into UTC months. The user thinks in local days. Both meet only here: an inclusive range of local
days becomes one half-open interval of UTC seconds, and that interval names the months it needs.
"""
from __future__ import annotations

from bisect import bisect_right
import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import hashlib
import json
import time
from zoneinfo import ZoneInfo

from sqlalchemy import case, exists, func, select
from sqlalchemy.orm import Session

from ..db.models import AnalysisRun, Archive, Game, Player, PlayerGame
from ..errors import AppError
from . import games

DAY = 86400


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ValueError, KeyError, OSError) as error:
        raise AppError("INVALID_TIMEZONE", 422, "This is not an IANA time zone, such as Asia/Ho_Chi_Minh") from error


def day_of(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError as error:
        raise AppError("INVALID_DATE_RANGE", 422, "Dates look like 2026-12-31") from error


def midnight(day: date, place: ZoneInfo) -> int:
    """The first moment of a local day. Days have 23 or 25 hours when the clocks change."""
    return int(datetime(day.year, day.month, day.day, tzinfo=place).timestamp())


def interval(first: str | None, last: str | None, place: ZoneInfo) -> tuple[int, int] | None:
    """Both days are included. Either none or both are given."""
    if first is None and last is None:
        return None
    if first is None or last is None:
        raise AppError("INVALID_DATE_RANGE", 422, "Supply the first and the last day")
    begin, end = day_of(first), day_of(last)
    if begin > end:
        raise AppError("INVALID_DATE_RANGE", 422, "The first day comes after the last one")
    return midnight(begin, place), midnight(end + timedelta(1), place)


def conditions(player_id: int, wanted, span: tuple[int, int] | None) -> list:
    """One list of conditions for cards, totals and calendar, so that their numbers always agree."""
    found = [PlayerGame.player_id == player_id]
    if span:
        found += [Game.end_time_utc >= span[0], Game.end_time_utc < span[1]]
    if wanted.outcome:
        found.append(PlayerGame.derived_outcome == wanted.outcome)
    if wanted.side:
        found.append(PlayerGame.player_color == wanted.side)
    if wanted.time_class:
        found.append(Game.time_class == wanted.time_class)
    if wanted.review:
        reviewed = exists().where(AnalysisRun.game_id == Game.id, AnalysisRun.status == "completed")
        found.append(reviewed if wanted.review == "analyzed" else ~reviewed)
    if text := wanted.opponent.strip().casefold():
        rival = case((PlayerGame.player_color == "white", Game.black_name), else_=Game.white_name)
        found.append(func.instr(func.lower(rival), text) > 0)
    return found


def signature(wanted, player: str) -> str:
    """Names the list that a cursor belongs to, the player included. A cursor of another list would skip or repeat games."""
    fields = wanted.model_dump(exclude={"cursor", "limit"}) | dict(player=player)
    return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()[:12]


def totals(db: Session, rules: list) -> dict[str, int]:
    rows = db.execute(select(PlayerGame.derived_outcome, func.count()).join(Game, Game.id == PlayerGame.game_id).where(*rules).group_by(PlayerGame.derived_outcome))
    count = {"win": 0, "draw": 0, "loss": 0} | {outcome: number for outcome, number in rows}
    return dict(total=sum(count.values()), wins=count["win"], draws=count["draw"], losses=count["loss"])


@dataclass(frozen=True)
class Known:
    """What was downloaded for a player, and when."""
    archives: dict[str, tuple[str, int | None, int]]  # month: status, last success, fresh until
    index_seen: int
    index_fresh: int
    now: int
    lead: int = 0  # Lichess files a game under the month it began in, so a day needs the day before it too
    listed: bool = True  # the site lists the months that have games; Lichess lists none, so the months are made here

    @classmethod
    def load(cls, db: Session, row: Player) -> "Known":
        rows = db.execute(select(Archive.year_month, Archive.status, Archive.last_success_at, Archive.fresh_until).where(Archive.player_id == row.id))
        lichess = row.provider == "lichess"
        return cls({month: (status, seen, fresh) for month, status, seen, fresh in rows}, row.fetched_at, row.index_json.get("freshUntil", 0), games.now(),
                   DAY if lichess else 0, not lichess)

    def state(self, month: str, end: int) -> str:
        """`loaded` and `empty` are certain for games before `end`. Chess.com can be a day late, and nothing is asked twice in ten minutes."""
        needed = min(end + DAY, games._end(month), self.now - games.RECHECK)
        if month not in self.archives:
            # A month missing from a made-up list is only one that began after the list was made.
            return "empty" if self.listed and (self.index_seen >= needed or self.index_fresh > self.now) else "notLoaded"
        status, seen, fresh = self.archives[month]
        if status != "synced":
            return "failed" if status == "error" else "notLoaded"
        return "loaded" if seen >= needed or fresh > self.now else "stale"

    def months(self, span: tuple[int, int] | None) -> dict[str, str]:
        """The months of a period, oldest first. Nothing lies before the first listed month or in the future.

        On Lichess a correspondence game is filed under the month it began in, however long ago, so every earlier
        month must have been downloaded once before a day can be called certain.
        """
        begin, end = span or (0, self.now + 1)
        begin -= self.lead if span else 0
        latest = time.strftime("%Y-%m", time.gmtime(min(end - 1, self.now)))
        earlier = span is not None and not self.listed
        first = time.strftime("%Y-%m", time.gmtime(max(begin, 0)))
        month = min([*self.archives, time.strftime("%Y-%m", time.gmtime(self.index_seen))])
        month = month if earlier else max(first, month)
        found = {}
        while begin <= self.now and month <= latest:
            found[month] = self.state(month, 0 if month < first else end)
            year, number = map(int, month.split("-"))
            month = f"{year + number // 12}-{number % 12 + 1:02}"
        return found


def certain(states: dict[str, str]) -> dict:
    count = lambda name: sum(state == name for state in states.values())
    missing, failed, stale = count("notLoaded"), count("failed"), count("stale")
    return dict(complete=missing + failed + stale == 0, not_loaded=missing, failed=failed, stale=stale)


def local_month(archive: str | None, place) -> str | None:
    """The local month of the first moment of a UTC archive month. West of UTC it is the month before."""
    if archive is None:
        return None
    return datetime(int(archive[:4]), int(archive[5:]), 1, tzinfo=ZoneInfo("UTC")).astimezone(place).strftime("%Y-%m")


def month_days(db: Session, row: Player, wanted, month: str) -> dict:
    """Games on each day of a local month. A day without games is only called empty when its months are certain."""
    year, number = int(month[:4]), int(month[5:])
    place, size = zone(wanted.tz), calendar.monthrange(year, number)[1]
    edges = [midnight(date(year, number, 1) + timedelta(n), place) for n in range(size + 1)]
    counts = [0] * size
    rules = conditions(row.id, wanted, (edges[0], edges[-1]))
    for (moment,) in db.execute(select(Game.end_time_utc).join(PlayerGame, PlayerGame.game_id == Game.id).where(*rules)):
        counts[bisect_right(edges, moment) - 1] += 1
    known = Known.load(db, row)
    days = [dict(date=f"{month}-{n + 1:02}", count=counts[n], known=certain(known.months((edges[n], edges[n + 1])))["complete"], future=edges[n] > known.now) for n in range(size)]
    return dict(month=month, days=days, coverage=certain(known.months((edges[0], edges[-1]))), oldest_month=local_month(min(known.archives, default=None), place))


def cover(factory, client: dict, name: str, span: tuple[int, int]) -> dict:
    """Download the months of a period that are not certain yet, newest first and a bounded number at a time.

    The first failure ends it and is reported. What was downloaded before it stays.
    """
    def look() -> tuple[Player, Known, list[str]]:
        with factory() as db:
            row = games.player(db, name)
            known = Known.load(db, row)
        return row, known, [m for m, state in known.months(span).items() if state not in ("loaded", "empty")]
    row, known, due = look()
    if any(month not in known.archives for month in due):
        games._index(factory, client, row.normalized_username, row)
        row, known, due = look()
    due = [month for month in reversed(due) if month in known.archives]
    for month in due[:games.MAX_MONTHS]:
        games._month(factory, client, row.normalized_username, month)
    return dict(loaded=len(due[:games.MAX_MONTHS]), remaining=len(due[games.MAX_MONTHS:]))
