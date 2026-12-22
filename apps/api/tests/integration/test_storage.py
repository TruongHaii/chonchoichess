import dataclasses
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app import db as database
from app.db.models import AnalysisRun, Base, Game, SavedMove
from app.coach.service import Coach
from app.main import create
from app.settings import Settings
from app.tools.runner import ToolRuns
from unittest import mock
from tests.conftest import ORIGIN, ScriptedEngine, provider_game
from tests.fixtures import golden


def tables(path):
    with sqlite3.connect(path) as db:
        return {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_fresh_database_matches_the_models(tmp_path):
    engine = database.connect(tmp_path / "new.sqlite")
    database.migrate(engine)
    database.migrate(engine)  # nothing left to do
    assert database.revision(engine) == "0005"
    assert tables(tmp_path / "new.sqlite") == set(Base.metadata.tables) | {"alembic_version"}
    with engine.connect() as db:
        assert db.execute(text("PRAGMA journal_mode")).scalar() == "wal" and db.execute(text("PRAGMA foreign_keys")).scalar() == 1
        from alembic.autogenerate import compare_metadata
        from alembic.runtime.migration import MigrationContext
        assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    assert [p.name for p in tmp_path.glob("*.before-*")] == []


def test_failed_migration_changes_nothing_and_leaves_a_backup(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite"
    engine = database.connect(path)
    database.migrate(engine)
    with engine.begin() as db:
        db.execute(text("UPDATE alembic_version SET version_num='0000'"))
        db.execute(text("CREATE TABLE mine(x)"))
        db.execute(text("INSERT INTO mine VALUES('keep')"))

    def broken(config, _target):
        config.attributes["connection"].execute(text("CREATE TABLE half_done(x)"))
        config.attributes["connection"].execute(text("DELETE FROM mine"))
        raise RuntimeError("migration bug")
    monkeypatch.setattr(database.command, "upgrade", broken)
    with pytest.raises(RuntimeError):
        database.migrate(engine)
    with engine.connect() as db:
        assert db.execute(text("SELECT x FROM mine")).scalar() == "keep"
    assert "half_done" not in tables(path)
    saved, = tmp_path.glob("old.before-*.sqlite")
    with sqlite3.connect(saved) as db:
        assert db.execute("SELECT x FROM mine").fetchone() == ("keep",)


def test_constraints(client, imported):
    name = imported()
    factory = client.app.state.factory
    with factory() as db:
        row = db.get(Game, name)
        values = {c.name: getattr(row, c.name) for c in Game.__table__.columns}
    for change in (dict(id="other"), dict(source_game_key="other")):
        with pytest.raises(IntegrityError), factory.begin() as db:
            db.add(Game(**values | change))
    with pytest.raises(IntegrityError), factory.begin() as db:
        db.add(SavedMove(game_id="missing", ply=1, kind="manual", note="", created_at=1))
    run = dict(game_id=name, preset="quick", engine_json={}, profile_json={}, versions_json={}, input_hash="x", cache_key="same", progress=0, total=1, created_at=1)
    with factory.begin() as db:
        db.add(AnalysisRun(id="a", status="completed", **run))
        db.add(AnalysisRun(id="b", status="completed", **run))  # history is kept
    with pytest.raises(IntegrityError), factory.begin() as db:
        db.add(AnalysisRun(id="c", status="running", **run))
        db.add(AnalysisRun(id="d", status="running", **run))
    with factory() as db:
        assert set(db.scalars(select(AnalysisRun.id))) == {"a", "b"}


def test_backup_and_restore_while_running(client, config, imported, tmp_path):
    name = imported()
    saved = database.backup(config.database, tmp_path / "backups/one.sqlite")
    assert saved.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError):
        database.backup(config.database, saved)
    assert client.delete(f"/api/v1/games/{name}").json() == {"deleted": 1}
    assert client.get(f"/api/v1/games/{name}").status_code == 404
    kept = database.restore(saved, config.database)
    assert client.get(f"/api/v1/games/{name}").status_code == 200
    assert kept.exists()
    (tmp_path / "broken.sqlite").write_bytes(b"SQLite format 3\0" + b"x" * 5000)
    sqlite3.connect(tmp_path / "foreign.sqlite").execute("CREATE TABLE t(x)")
    for bad in ("broken.sqlite", "foreign.sqlite", "missing.sqlite"):
        with pytest.raises((ValueError, sqlite3.DatabaseError)):
            database.restore(tmp_path / bad, config.database)
    assert client.get(f"/api/v1/games/{name}").status_code == 200


def test_bookmarks_notes_and_automatic_moves(client, reviewed, imported):
    run = reviewed()
    body = dict(gameId=run["gameId"], ply=7, note="look\x07\nagain")
    first = client.post("/api/v1/saved-moves", json=body)
    assert (first.status_code, first.json()["note"], first.json()["san"], first.json()["kind"]) == (201, "look\nagain", "Qxf7#", "manual")
    again = client.post("/api/v1/saved-moves", json=body | dict(note="changed"))
    assert (again.status_code, again.json()["id"], again.json()["note"]) == (200, first.json()["id"], "changed")
    assert client.post("/api/v1/saved-moves", json=body | dict(ply=8)).json()["error"]["code"] == "PLY_OUT_OF_RANGE"
    other = imported(golden.TIMEOUT)
    assert client.post("/api/v1/saved-moves", json=dict(gameId=other, ply=1, runId=run["id"])).json()["error"]["code"] == "RUN_MISMATCH"
    assert run["moves"][6]["classification"] == "great"  # saved by the review itself
    items = client.get(f"/api/v1/saved-moves?gameId={run['gameId']}").json()["items"]
    assert {(i["kind"], i["category"]) for i in items} == {("manual", None), ("auto", "great")}
    assert client.delete(f"/api/v1/saved-moves/{first.json()['id']}").json() == {"deleted": 1}
    assert client.delete(f"/api/v1/saved-moves/{first.json()['id']}").status_code == 404


def test_a_bookmark_made_during_the_review_keeps_the_review_complete(client, imported, scripted):
    """The review saves Great and Brilliant moves itself. A bookmark of the same move with the same run comes first."""
    import threading
    scripted.hold = threading.Event()
    game = imported()
    begun = client.post(f"/api/v1/games/{game}/analyses", json={}).json()
    mine = client.post("/api/v1/saved-moves", json=dict(gameId=game, ply=7, runId=begun["id"], note="mine"))
    assert mine.status_code == 201
    scripted.hold.set()
    client.app.state.jobs.wait(begun["id"])
    run = client.get(f"/api/v1/analyses/{begun['id']}").json()
    assert run["status"] == "completed" and run["moves"][6]["classification"] == "great"
    items = client.get(f"/api/v1/saved-moves?gameId={game}").json()["items"]
    assert [(i["ply"], i["kind"], i["note"]) for i in items] == [(7, "manual", "mine")]  # kept as written, not duplicated


def test_export_and_deletion(client, provider, reviewed):
    provider.add("2026-01", provider_game(1), provider_game(2, golden.CASTLING, "Beta", "Alpha", ("agreed", "agreed")))
    client.post("/api/v1/players/import", json=dict(username="alpha"))
    run = reviewed()
    data = client.get("/api/v1/export").json()
    assert (len(data["game"]), len(data["player_game"]), len(data["analysis_run"][0]["moves"])) == (3, 2, 7)
    assert client.delete("/api/v1/players/alpha").json() == {"deleted": 2}
    assert client.get("/api/v1/players/alpha/games").json()["error"]["code"] == "PLAYER_NOT_IMPORTED"
    assert client.get(f"/api/v1/analyses/{run['id']}").status_code == 200  # the offline game stays
    assert client.delete(f"/api/v1/analyses/{run['id']}").json() == {"deleted": 1}
    assert client.get(f"/api/v1/analyses/{run['id']}").json()["error"]["code"] == "ANALYSIS_NOT_FOUND"


def test_only_this_computer_and_this_site(client):
    body = dict(json=dict(pgn=golden.MATE))
    for headers in ({"Origin": "https://evil.example"}, {"Origin": "http://127.0.0.1:9999"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
        reply = client.post("/api/v1/games/import-pgn", headers=headers, **body)
        assert (reply.status_code, reply.json()["error"]["code"]) == (403, "FORBIDDEN_ORIGIN"), headers
    for host in ("evil.example", "evil.example:8100", "127.0.0.1.evil.example:8100", "192.168.1.5:8100", ""):
        assert client.get("/api/v1/health", headers={"Host": host}).json()["error"]["code"] == "FORBIDDEN_HOST", host
    for origin in (ORIGIN, "http://localhost:5273"):
        assert client.post("/api/v1/games/import-pgn", headers={"Origin": origin}, **body).is_success
    reply = client.get("/api/v1/health")
    assert "access-control-allow-origin" not in reply.headers and "frame-ancestors 'none'" in reply.headers["content-security-policy"]


def test_errors_are_uniform_and_reveal_nothing(client, monkeypatch):
    large = client.post("/api/v1/games/import-pgn", content=b"x" * 600_000, headers={"Content-Type": "application/json"})
    assert (large.status_code, large.json()["error"]["code"]) == (413, "BODY_TOO_LARGE")
    wrong = client.post("/api/v1/games/import-pgn", json=dict(pgn=1, path="/etc/passwd")).json()
    assert wrong["error"]["code"] == "INVALID_REQUEST" and {f["field"] for f in wrong["error"]["details"]["fields"]} == {"pgn", "path"}
    assert client.get("/api/v1/nothing").json()["error"]["code"] == "NOT_FOUND"
    monkeypatch.setattr("app.services.games.game", lambda *_: 1 / 0)
    broken = client.delete("/api/v1/games/x")
    assert broken.status_code == 500 and "ZeroDivision" not in broken.text and broken.json()["requestId"] == broken.headers["x-request-id"]


def test_built_website_is_served_without_leaving_its_folder(config, provider):
    config.web_dist.mkdir()
    (config.web_dist / "index.html").write_text("<title>site</title>")
    (config.web_dist.parent / "secret.txt").write_text("secret")
    with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=ScriptedEngine), base_url=ORIGIN) as client:
        assert "site" in client.get("/players/alpha").text
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/missing.js"):
            reply = client.get(path)
            assert reply.status_code == 404 and "secret" not in reply.text, path


def test_settings_are_bounded(monkeypatch):
    from app.settings import Settings
    for name, value in (("CHESS_LAB_THREADS", "0"), ("CHESS_LAB_HASH_MB", "99999"), ("CHESS_LAB_PORT", "80")):
        with monkeypatch.context() as patch, pytest.raises(ValueError):
            patch.setenv(name, value)
            Settings()
    assert dataclasses.is_dataclass(Settings)


def test_the_log_names_no_player(client, caplog):
    caplog.set_level("INFO")
    client.post("/api/v1/players/import", json=dict(username="alpha"))
    client.get("/api/v1/players/alpha/games")
    client.get("/api/v1/players/alpha/nothing")
    lines = [r.getMessage() for r in caplog.records if r.name.startswith("app") or "ms" in r.getMessage()]
    assert any("/players/{username}/games 200" in line for line in lines), lines
    assert "alpha" not in " ".join(lines).lower()


@pytest.mark.parametrize("damage", [b"not a database at all", b"SQLite format 3\0" + b"x" * 5000, b""])
def test_restore_replaces_a_damaged_database_and_keeps_it(tmp_path, damage):
    good, target = tmp_path / "good.sqlite", tmp_path / "live.sqlite"
    engine = database.connect(tmp_path / "source.sqlite")
    database.migrate(engine)
    engine.dispose()
    database.backup(tmp_path / "source.sqlite", good)
    target.write_bytes(damage)
    (tmp_path / "live.sqlite-wal").write_bytes(b"old")
    kept = database.restore(good, target)
    database.check(target)
    assert kept.read_bytes() == damage
    assert not list(tmp_path.glob("*.part")) and not (tmp_path / "live.sqlite-wal").exists()


def test_saved_moves_have_their_real_number_and_go_at_once(client):
    late = golden.game("1... Kd7 2. Kd2 Kd6", "1/2-1/2", SetUp="1", FEN="4k3/8/8/8/8/8/4P3/4K3 b - - 0 30")
    game = client.post("/api/v1/games/import-pgn", json=dict(pgn=late)).json()["id"]
    saved = client.post("/api/v1/saved-moves", json=dict(gameId=game, ply=2, note="")).json()
    assert (saved["san"], saved["side"], saved["fullmove"]) == ("Kd2", "white", 31)
    runs = []
    for _ in range(2):
        runs.append(client.post(f"/api/v1/games/{game}/analyses", json=dict(force=True)).json()["id"])
        client.app.state.jobs.wait(runs[-1])
    with client.app.state.factory.begin() as db:  # what two reviews of one game leave
        db.execute(text("DELETE FROM saved_move WHERE kind='auto'"))
        db.add_all(SavedMove(profile="local", game_id=game, ply=ply, run_id=run, kind="auto", category="great", note="", created_at=n) for n, run in enumerate(runs) for ply in (1, 3))
    listed = lambda: {(i["kind"], i["ply"]): i["id"] for i in client.get(f"/api/v1/saved-moves?gameId={game}").json()["items"]}
    assert set(listed()) == {("manual", 2), ("auto", 1), ("auto", 3)}
    client.delete(f"/api/v1/saved-moves/{listed()['auto', 3]}")
    assert set(listed()) == {("manual", 2), ("auto", 1)}


def test_the_lichess_migration_keeps_every_row_and_link(tmp_path, provider, scripted):
    """Copying `game` with foreign keys on would delete its moves and reviews. Every row has to be there afterwards."""
    path = tmp_path / "old.sqlite"
    engine = database.connect(path)
    database.migrate(engine, "0001")
    config = dataclasses.replace(Settings(), database=path, port=8100, web_port=5273, web_dist=tmp_path / "dist", queue=3)
    provider.add("2026-01", provider_game(1), provider_game(2, golden.MATE, results=("win", "checkmated")))
    real_migrate = database.migrate
    with mock.patch.object(database, "migrate", lambda engine: None), mock.patch.object(ToolRuns, "start", lambda self: None), mock.patch.object(Coach, "start", lambda self: None):  # an app of that time
        with TestClient(create(config, transport=httpx.MockTransport(provider), make_engine=lambda: scripted), base_url=ORIGIN) as client:
            assert client.post("/api/v1/players/import", json=dict(username="alpha")).is_success
            game = client.get("/api/v1/players/alpha/games").json()["items"][0]["id"]
            client.get(f"/api/v1/games/{game}")
            run = client.post(f"/api/v1/games/{game}/analyses", json={}).json()
            client.app.state.jobs.wait(run["id"])
            assert client.post("/api/v1/saved-moves", json=dict(gameId=game, ply=1, note="mine")).is_success
    before = everything(path)
    assert before["move"] and before["analysis_run"] and before["player_game"] and before["saved_move"]
    real_migrate(engine)
    assert database.revision(engine) == "0005"
    assert {k: v for k, v in everything(path).items() if k not in ("tool_run", "coach_thread", "coach_message", "training_item", "training_attempt", "visitor", "visitor_game")} == before
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == [] and db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert "lichess" in db.execute("SELECT sql FROM sqlite_master WHERE name='game'").fetchone()[0]
    with engine.connect() as db:
        assert db.execute(text("PRAGMA foreign_keys")).scalar() == 1  # and they are on again
        from alembic.autogenerate import compare_metadata
        from alembic.runtime.migration import MigrationContext
        assert compare_metadata(MigrationContext.configure(db), Base.metadata) == []
    saved, = tmp_path.glob("old.before-0005-*.sqlite")
    assert everything(saved) == before


def everything(path) -> dict:
    with sqlite3.connect(path) as db:
        names = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version' ORDER BY name")]
        return {n: sorted(map(repr, db.execute(f'SELECT * FROM "{n}"'))) for n in names}


def test_a_migration_that_breaks_a_link_changes_nothing(tmp_path, monkeypatch, client, imported):
    game = imported()
    client.get(f"/api/v1/games/{game}")
    engine = client.app.state.database
    with engine.begin() as db:
        db.execute(text("UPDATE alembic_version SET version_num='0001'"))
    before = everything(engine.url.database)

    def careless(config, _target):
        config.attributes["connection"].execute(text("DELETE FROM game"))  # its moves stay behind
    monkeypatch.setattr(database.command, "upgrade", careless)
    with pytest.raises(RuntimeError, match="broken links"):
        database.migrate(engine)
    assert everything(engine.url.database) == before


def test_practice_of_the_owner_survives_the_visitor_migration(tmp_path):
    """0005 gives every practice position a profile. The owner's become "local" and nothing else changes."""
    path = tmp_path / "old.sqlite"
    engine = database.connect(path)
    database.migrate(engine, "0004")
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO player VALUES (1, 'chesscom', 'alpha', 'Alpha', '{}', 0, '{}')")
        db.execute("INSERT INTO game (id, source, source_game_key, pgn, pgn_hash, initial_fen, white_name, black_name, final_result, termination, rules, ply_count, headers_json, ingested_at)"
                   " VALUES ('g', 'pgn', 'k', '', '', '', 'a', 'b', '*', '', 'chess', 1, '{}', 0)")
        db.execute("INSERT INTO analysis_run (id, game_id, status, preset, engine_json, profile_json, versions_json, input_hash, cache_key, progress, total, created_at)"
                   " VALUES ('r', 'g', 'completed', 'quick', '{}', '{}', '{}', '', 'c', 1, 1, 0)")
        db.execute("INSERT INTO training_item (id, player_id, game_id, run_id, ply, fen, side, played_uci, solutions_json, best_chance, margin, motifs_json, state, hints, created_at, due_at)"
                   " VALUES ('t', 1, 'g', 'r', 1, '', 'white', 'e2e4', '[]', 50, 3, '[]', 'solved', 0, 0, 0)")
    database.migrate(engine)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id, profile, state FROM training_item").fetchall() == [("t", "local", "solved")]
        db.execute("INSERT INTO training_item (id, profile, player_id, game_id, run_id, ply, fen, side, played_uci, solutions_json, best_chance, margin, motifs_json, state, hints, created_at, due_at)"
                   " VALUES ('u', 'v1', 1, 'g', 'r', 1, '', 'white', 'e2e4', '[]', 50, 3, '[]', 'new', 0, 0, 0)")  # the same position for a visitor
