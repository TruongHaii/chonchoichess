"""Players, archives and games: what is stored, and how it is listed."""
from __future__ import annotations

import base64
import calendar
import hashlib
import json
import time

from sqlalchemy import func, select, tuple_
from sqlalchemy.orm import Session, sessionmaker

from ..db.models import AnalysisRun, Archive, Game, Move, Player, PlayerGame, SavedMove
from ..errors import AppError
from . import chesscom, pgn

FIRST_PAGE, FIRST_MONTHS, MAX_MONTHS = 30, 4, 12
RECHECK = 600  # seconds
DRAWS = ("agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient")
LOSSES = ("checkmated", "resigned", "timeout", "abandoned", "lose")


def now() -> int:
    return int(time.time())


def player(db: Session, name: str) -> Player:
    row = db.scalar(select(Player).where(Player.normalized_username == chesscom.username(name)))
    if row is None:
        raise AppError("PLAYER_NOT_IMPORTED", 404, "This player has not been imported yet")
    return row


def game(db: Session, game_id: str) -> Game:
    row = db.get(Game, game_id)
    if row is None:
        raise AppError("GAME_NOT_FOUND", 404, "This game is not stored here")
    return row


def import_player(factory: sessionmaker[Session], client: chesscom.Client, value: str) -> dict:
    """Profile, month list and enough recent months for a first page. Offline, stored data is used."""
    name = chesscom.username(value)
    with factory() as db:
        known = db.scalar(select(Player).where(Player.normalized_username == name))
    try:
        if known is None or known.index_json.get("freshUntil", 0) <= now():
            _index(factory, client, name, known)
        sync(factory, client, name, first=True)
        offline = False
    except AppError as error:
        if known is None or not error.retryable:
            raise
        offline = True
    with factory() as db:
        row = player(db, name)
        return dict(player=row, coverage=coverage(db, row), offline=offline)


def _index(factory, client, name: str, known: Player | None) -> None:
    profile = client.profile(name)
    meta = known.index_json if known else {}
    index = client.archives(name, meta.get("etag"), meta.get("lastModified"))
    data = profile.data or {}
    kept = {k: data[k] for k in ("username", "name", "title", "country", "joined", "status", "url") if isinstance(data.get(k), (str, int))}
    with factory.begin() as db:
        row = db.scalar(select(Player).where(Player.normalized_username == name))
        if row is None:
            row = Player(provider="chesscom", normalized_username=name, index_json={})
            db.add(row)
        # The profile URL keeps the owner's spelling of the name; `username` itself is lower case.
        shown = pgn.clean(str(kept.get("url", "")).rsplit("/", 1)[-1], 40)
        row.display_name = shown if shown.casefold() == name else name
        row.profile_json, row.fetched_at = {k: pgn.clean(v, 200) if isinstance(v, str) else v for k, v in kept.items()}, now()
        row.index_json = dict(etag=index.etag or meta.get("etag"), lastModified=index.last_modified or meta.get("lastModified"), freshUntil=now() + index.max_age)
        db.flush()
        if index.data is not None:
            urls = index.data.get("archives")
            months = {m for u in urls if isinstance(u, str) and (m := chesscom.month_of(u, name))} if isinstance(urls, list) else set()
            have = set(db.scalars(select(Archive.year_month).where(Archive.player_id == row.id)))
            db.add_all(Archive(player_id=row.id, year_month=m, status="known", fresh_until=0, stored=0, skipped_json={}) for m in sorted(months - have))


def sync(factory, client, value: str, months: list[str] | None = None, older: int = 0, first: bool = False) -> list[dict]:
    """Download named months, the next older ones, or everything new. Newest first, one at a time."""
    name, done = chesscom.username(value), []
    with factory() as db:
        row = player(db, name)
    if months is None and not older and not first and row.index_json.get("freshUntil", 0) <= now():
        _index(factory, client, name, row)  # a month may have begun since the import
    with factory() as db:
        known = list(db.execute(select(Archive.year_month, Archive.status, Archive.last_success_at).where(Archive.player_id == row.id).order_by(Archive.year_month.desc())))
    if months is not None:
        unknown = sorted(set(months) - {m for m, *_ in known})
        if unknown:
            raise AppError("MONTH_NOT_AVAILABLE", 404, "Chess.com lists no games for this month", months=unknown)
        wanted = sorted(set(months), reverse=True)[:MAX_MONTHS]
    elif older:
        wanted = [m for m, status, _ in known if status != "synced"][:min(older, MAX_MONTHS)]
    else:
        # The newest month, months that went on after their last download, and months without any that came after those.
        last = max((m for m, status, _ in known if status == "synced"), default="9999")
        due = {m for m, status, seen in known if m > last or (status == "synced" and seen < _end(m))} | {m for m, *_ in known[:1]}
        wanted = sorted(due, reverse=True)[:MAX_MONTHS]
    for month in wanted:
        done.append(_month(factory, client, name, month))
    if first:
        for month in [m for m, *_ in known[:FIRST_MONTHS] if m not in wanted]:
            if _stored(factory, name) >= FIRST_PAGE:
                break
            done.append(_month(factory, client, name, month))
    return done


def cover(factory, client, value: str, start: int, end: int) -> None:
    """Download what Chess.com may have for a short period before it is shown. Its months are in UTC.

    Nothing is asked twice within ten minutes. A month that was never downloaded has to work, so that a failed download
    never looks like a day without games. A refresh of stored games may fail.
    """
    name = chesscom.username(value)
    if start > now():
        return
    wanted = {time.strftime("%Y-%m", time.gmtime(moment)) for moment in (start, min(end - 1, now()))}
    row, months = _months(factory, name)
    if max(wanted) > max(months, default="") and max(row.index_json.get("freshUntil", 0), row.fetched_at + RECHECK) <= now():
        _index(factory, client, name, row)
        row, months = _months(factory, name)
    for month in sorted(wanted & months.keys(), reverse=True):
        status, seen = months[month]
        if status != "synced":
            _month(factory, client, name, month)
        elif seen < min(end + 86400, now() - RECHECK):  # Chess.com can be a day late
            try:
                _month(factory, client, name, month)
            except AppError as error:
                if not error.retryable:
                    raise


def _months(factory, name: str) -> tuple[Player, dict]:
    with factory() as db:
        row = player(db, name)
        return row, {m: (status, seen) for m, status, seen in db.execute(
            select(Archive.year_month, Archive.status, Archive.last_success_at).where(Archive.player_id == row.id))}


def _end(month: str) -> int:
    """When a month is surely complete: Chess.com can be a day late."""
    year, number = map(int, month.split("-"))
    return calendar.timegm((year + number // 12, number % 12 + 1, 2, 0, 0, 0))


def _stored(factory, name: str) -> int:
    with factory() as db:
        return db.scalar(select(func.count()).select_from(PlayerGame).join(Player).where(Player.normalized_username == name))


def _month(factory, client, name: str, month: str) -> dict:
    find = select(Archive).join(Player, Player.id == Archive.player_id).where(Player.normalized_username == name, Archive.year_month == month)
    with factory() as db:
        archive = db.scalar(find)
    if archive.status == "synced" and archive.fresh_until > now():
        return dict(month=month, status="fresh", added=0)
    try:
        reply = client.month(name, month, archive.etag, archive.last_modified)
    except AppError:
        with factory.begin() as db:
            row = db.scalar(find)
            row.status = "synced" if row.last_success_at else "error"
        raise
    if reply.data is None:
        with factory.begin() as db:
            row = db.scalar(find)
            row.status, row.last_success_at, row.fresh_until = "synced", now(), now() + reply.max_age
        return dict(month=month, status="unchanged", added=0)
    items = reply.data.get("games")
    if not isinstance(items, list):
        raise AppError("PROVIDER_ERROR", 502, "Chess.com gave an unexpected answer")
    with factory() as db:
        keys = {k for k in map(_key, items) if k}
        stored = set(db.scalars(select(Game.source_game_key).where(Game.source_game_key.in_(sorted(keys))))) if len(keys) < 30000 else set()
    skipped: dict[str, int] = {}
    fresh, links = [], []
    for item in items:
        values, reason = _convert(item, name, stored)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        if values["game"]:
            fresh.append(values["game"])
            stored.add(values["key"])
        links.append(values)
    with factory.begin() as db:  # the month appears completely or not at all
        row = db.scalar(find)
        for values in fresh:
            if not db.scalar(select(Game.id).where(Game.source_game_key == values["source_game_key"])):
                db.add(Game(**values))
        db.flush()
        added = 0
        for link in links:
            game_id, result = db.execute(select(Game.id, Game.final_result).where(Game.source_game_key == link["key"])).one()
            if db.get(PlayerGame, (row.player_id, game_id)) is None:
                db.add(PlayerGame(player_id=row.player_id, game_id=game_id, player_color=link["color"], derived_outcome=outcome(result, link["color"])))
                added += 1
        row.status, row.last_success_at, row.fresh_until = "synced", now(), now() + reply.max_age
        row.etag, row.last_modified, row.stored, row.skipped_json = reply.etag, reply.last_modified, len(links), skipped
    return dict(month=month, status="updated", added=added)


def _key(item) -> str | None:
    if not isinstance(item, dict):
        return None
    name = item.get("uuid") or item.get("url")
    return f"chesscom:{name}" if isinstance(name, str) and name else None


def outcome(result: str, color: str) -> str:
    return "draw" if result == "1/2-1/2" else "win" if (result == "1-0") == (color == "white") else "loss"


def _convert(item, name: str, stored: set[str]) -> tuple[dict, str | None]:
    """One provider game, or the reason it is left out."""
    key = _key(item)
    if key is None:
        return {}, "invalid"
    if item.get("rules") != "chess":
        return {}, "variant"
    sides = {side: item.get(side) if isinstance(item.get(side), dict) else {} for side in ("white", "black")}
    color = next((side for side, row in sides.items() if str(row.get("username", "")).casefold() == name), None)
    if color is None:
        return {}, "invalid"
    if key in stored:
        return dict(key=key, color=color, game=None), None
    if not isinstance(item.get("pgn"), str) or not isinstance(item.get("end_time"), int):
        return {}, "unfinished"
    try:
        parsed = pgn.parse(item["pgn"])
    except AppError as error:
        return {}, "unfinished" if error.code == "GAME_UNFINISHED" else "variant" if error.code == "VARIANT_UNSUPPORTED" else "invalid"
    codes = {side: str(row.get("result", "")) for side, row in sides.items()}
    if _provider_result(codes) not in (None, parsed.result):
        return {}, "invalid"
    loser = {"1-0": "black", "0-1": "white"}.get(parsed.result)
    detail = codes[loser] if loser else next((c for c in codes.values() if c in DRAWS), "")
    url = item.get("url") if isinstance(item.get("url"), str) and item["url"].startswith("https://www.chess.com/game/") else None
    rating = lambda side: sides[side].get("rating") if isinstance(sides[side].get("rating"), int) else None
    return dict(key=key, color=color, game=dict(
        id="g" + hashlib.sha256(key.encode()).hexdigest()[:20], source="chesscom", source_game_key=key, url=url,
        raw_hash=hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest(),
        white_name=pgn.clean(sides["white"].get("username"), 40), black_name=pgn.clean(sides["black"].get("username"), 40),
        white_rating=rating("white"), black_rating=rating("black"), white_result=codes["white"] or None, black_result=codes["black"] or None,
        termination=detail if detail in DRAWS + LOSSES and detail != "lose" else parsed.termination, end_time_utc=item["end_time"],
        time_class=pgn.clean(item.get("time_class"), 20) or None, time_control=pgn.clean(item.get("time_control"), 40) or None,
        rated=item.get("rated") if isinstance(item.get("rated"), bool) else None, **_common(parsed))), None


def _provider_result(codes: dict[str, str]) -> str | None:
    if codes["white"] == "win":
        return "1-0"
    if codes["black"] == "win":
        return "0-1"
    return "1/2-1/2" if codes["white"] in DRAWS and codes["black"] in DRAWS else None


def _common(parsed: pgn.Parsed) -> dict:
    return dict(pgn=parsed.pgn, pgn_hash=parsed.digest, initial_fen=parsed.initial_fen, final_result=parsed.result, rules="chess",
                ply_count=len(parsed.moves), headers_json=parsed.headers, ingested_at=now())


def import_pgn(factory, text: str) -> tuple[str, bool]:
    """Store a game for offline study. It belongs to no player. Returns (id, newly stored)."""
    parsed = pgn.parse(text)
    if not parsed.moves:
        raise pgn.refuse("PGN_NO_MOVES", "The game has no moves")
    head = parsed.headers
    identity = json.dumps([parsed.initial_fen, [m.uci() for m in parsed.moves], parsed.result, *(head.get(k, "") for k in ("White", "Black", "Date", "Round"))])
    key = "pgn:" + hashlib.sha256(identity.encode()).hexdigest()
    # Only ASCII digits: isdigit() alone also accepts characters such as "²" that int() refuses.
    rating = lambda name: int(v) if (v := head.get(name, "")).isascii() and v.isdigit() and 0 < int(v) < 4000 else None
    shown = lambda name: head.get(name, "") if head.get(name, "?") not in ("", "?") else "?"
    with factory.begin() as db:
        known = db.scalar(select(Game.id).where(Game.source_game_key == key))
        if known:
            return known, False
        row = Game(id="p" + key[4:24], source="pgn", source_game_key=key, url=None, raw_hash=None, white_name=shown("White")[:60], black_name=shown("Black")[:60],
                   white_rating=rating("WhiteElo"), black_rating=rating("BlackElo"), white_result=None, black_result=None, termination=parsed.termination,
                   end_time_utc=None, time_class=None, time_control=head.get("TimeControl", "")[:40] or None, rated=None, **_common(parsed))
        db.add(row)
        return row.id, True


def moves(factory, game_id: str) -> list[Move]:
    with factory() as db:
        found = list(db.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)))
        row = game(db, game_id)
    if len(found) == row.ply_count:
        return found
    parsed = pgn.rows(game_id, pgn.parse(row.pgn))  # before the transaction, which keeps other writers waiting
    with factory.begin() as db:
        game(db, game_id)
        have = set(db.scalars(select(Move.ply).where(Move.game_id == game_id)))
        db.add_all(Move(**values) for values in parsed if values["ply"] not in have)
    with factory() as db:
        return list(db.scalars(select(Move).where(Move.game_id == game_id).order_by(Move.ply)))


def coverage(db: Session, row: Player) -> dict:
    archives = list(db.scalars(select(Archive).where(Archive.player_id == row.id).order_by(Archive.year_month)))
    synced = [a for a in archives if a.status == "synced"]
    skipped: dict[str, int] = {}
    for archive in synced:
        for reason, count in archive.skipped_json.items():
            skipped[reason] = skipped.get(reason, 0) + count
    return dict(months_available=len(archives), months_synced=len(synced), oldest_synced=synced[0].year_month if synced else None,
                newest_synced=synced[-1].year_month if synced else None, has_older=len(synced) < len(archives),
                last_synced_at=max((a.last_success_at for a in synced), default=None), games_stored=sum(a.stored for a in synced), skipped=skipped)


def _cursor(text: str | None):
    if not text:
        return None
    try:
        moment, name = json.loads(base64.urlsafe_b64decode(text.encode() + b"=="))
        return int(moment), str(name)
    except (ValueError, TypeError) as error:
        raise AppError("INVALID_CURSOR", 422, "The cursor is not valid") from error


def page(db: Session, rows, cursor: str | None, limit: int, order) -> tuple[list, str | None]:
    """Keyset pages: a game that arrives later can neither repeat nor hide an earlier one."""
    if at := _cursor(cursor):
        rows = rows.where(tuple_(order, Game.id) < at)
    found = list(db.execute(rows.order_by(order.desc(), Game.id.desc()).limit(limit + 1)))
    more = None
    if len(found) > limit:
        last = found[limit - 1][0]
        more = base64.urlsafe_b64encode(json.dumps([getattr(last, order.key), last.id]).encode()).decode().rstrip("=")
    return found[:limit], more


def review_status(db: Session, ids: list[str]) -> dict[str, str]:
    """completed wins over a newer failed try, because its results are still shown."""
    found: dict[str, str] = {}
    for game_id, status in db.execute(select(AnalysisRun.game_id, AnalysisRun.status).where(AnalysisRun.game_id.in_(ids)).order_by(AnalysisRun.created_at)):
        if found.get(game_id) != "completed" or status in ("queued", "running"):
            found[game_id] = status
    return found


def delete_player(factory, name: str) -> int:
    """Remove a player and the games no other stored player needs, with their reviews."""
    with factory.begin() as db:
        row = player(db, name)
        mine = set(db.scalars(select(PlayerGame.game_id).where(PlayerGame.player_id == row.id)))
        shared = set(db.scalars(select(PlayerGame.game_id).where(PlayerGame.player_id != row.id)))
        db.delete(row)
        db.flush()
        for game_id in mine - shared:
            db.delete(db.get(Game, game_id))
        return len(mine - shared)


def export(db: Session) -> dict:
    """Everything the user made or downloaded, in one readable document."""
    def plain(row) -> dict:
        return {c.name: getattr(row, c.name) for c in row.__table__.columns}
    return dict(format="chess-position-lab-export", version=1, exportedAt=now(),
                **{model.__tablename__: [plain(r) for r in db.scalars(select(model))] for model in (Player, Game, PlayerGame, SavedMove)},
                analysis_run=[{**plain(r), "moves": [plain(m) for m in r.moves]} for r in db.scalars(select(AnalysisRun))])
