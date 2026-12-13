"""The checked-in contract is what the app serves. Regenerate it with: scripts/contract"""
import importlib.util
import json
from pathlib import Path

import pytest

from app import schemas

ROOT = Path(__file__).resolve().parents[4]
spec = importlib.util.spec_from_file_location("export_contract", ROOT / "scripts/export_contract.py")
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)


@pytest.fixture(scope="module")
def built():
    return export.build()


def test_files_match_the_app(built):
    stored = {str(p.relative_to(ROOT / "contracts")) for p in (ROOT / "contracts").rglob("*.json")}
    assert stored == set(built)
    for name, text in built.items():
        assert (ROOT / "contracts" / name).read_text() == text, name


@pytest.mark.parametrize("name, model", [("health", schemas.Health), ("player", schemas.PlayerReply), ("games", schemas.GamePage), ("calendar", schemas.CalendarMonth), ("game", schemas.GameDetail), ("analysis", schemas.Analysis),
                                         ("analysis-started", schemas.AnalysisStarted), ("saved-moves", schemas.SavedMoves), ("error", schemas.ErrorReply)])
def test_examples_follow_the_schema(built, name, model):
    data = json.loads(built[f"examples/{name}.json"])
    assert model.model_validate(data).model_dump(mode="json", by_alias=True) == data


def test_events_are_numbered_and_belong_to_one_run(built):
    events = [schemas.RunEvent.model_validate(e) for e in json.loads(built["examples/events.json"])]
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert len({(e.run_id, e.game_id) for e in events}) == 1
    assert [e.type for e in events][:2] == ["queued", "started"] and events[-1].type == "completed"
    moves = [schemas.MoveReview.model_validate(e.payload) for e in events if e.type == "move"]
    assert [m.ply for m in moves] == list(range(1, 8))


def test_planned_paths_exist(built):
    paths = {(method.upper(), path.removeprefix("/api/v1")) for path, row in json.loads(built["openapi.json"])["paths"].items() for method in row}
    assert paths >= {("GET", "/health"), ("POST", "/players/import"), ("GET", "/players/{username}/games"), ("POST", "/players/{username}/sync"), ("POST", "/games/import-pgn"),
                     ("GET", "/games/{game_id}"), ("POST", "/games/{game_id}/analyses"), ("GET", "/analyses/{run_id}"), ("GET", "/analyses/{run_id}/events"),
                     ("POST", "/analyses/{run_id}/cancel"), ("GET", "/saved-moves"), ("POST", "/saved-moves"), ("DELETE", "/saved-moves/{saved_id}"),
                     ("GET", "/players/{username}/calendar"), ("POST", "/players/{username}/cover"), ("GET", "/players/{username}/games/{game_id}/match"),
                     ("GET", "/tools"), ("POST", "/tools/{tool_id}/runs"), ("GET", "/tool-runs/{run_id}"), ("POST", "/tool-runs/{run_id}/cancel"), ("GET", "/games/{game_id}/tool-runs")}
    assert paths >= {("GET", "/coach"), ("POST", "/coach/questions"), ("GET", "/coach/questions/{message_id}"), ("POST", "/coach/questions/{message_id}/cancel"),
                     ("GET", "/coach/history"), ("DELETE", "/coach/history"), ("GET", "/coach/export"), ("GET", "/players/{username}/plan"),
                     ("GET", "/players/{username}/practice"), ("POST", "/players/{username}/practice"), ("DELETE", "/players/{username}/practice"),
                     ("POST", "/practice/{item_id}/attempts"), ("POST", "/practice/{item_id}/hint"), ("POST", "/practice/{item_id}/reveal")}  # milestone 4
