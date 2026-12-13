"""Write contracts/openapi.json and contracts/examples/*.json from the running app and a scripted engine."""
import dataclasses
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))

from fastapi.testclient import TestClient  # noqa: E402
import httpx  # noqa: E402

from app.main import create  # noqa: E402
from app.settings import Settings  # noqa: E402
from tests.conftest import ORIGIN, ChessCom, ScriptedEngine, provider_game  # noqa: E402
from tests.fixtures import golden  # noqa: E402


def steady(value):
    """Ids and times change with every run, the contract does not."""
    if isinstance(value, dict):
        return {k: "0" * 12 if k == "requestId" else steady(v) for k, v in value.items()}
    if isinstance(value, list):
        return [steady(v) for v in value]
    if isinstance(value, str):
        value = re.sub(r"^[0-9a-f]{32}$", "0" * 32, value)
        return re.sub(r"^20\d\d-\d\d-\d\dT[\d:.]+Z$", "2026-12-11T00:00:00Z", value)
    return value


def build() -> dict[str, str]:
    provider = ChessCom()
    provider.add("2026-01", provider_game(1), provider_game(2, golden.CASTLING, "Beta", "Alpha", ("agreed", "agreed")), provider_game(3, rules="chess960"))
    with tempfile.TemporaryDirectory() as temp:
        app = create(dataclasses.replace(Settings(), database=Path(temp) / "x.sqlite", port=8100, web_port=5273), transport=httpx.MockTransport(provider), make_engine=ScriptedEngine, sleep=lambda _: None)
        with TestClient(app, base_url=ORIGIN) as client:
            api = "/api/v1"
            found = dict(health=client.get(f"{api}/health").json(), player=client.post(f"{api}/players/import", json=dict(username="alpha")).json(),
                         games=client.get(f"{api}/players/alpha/games?limit=1").json(),
                         calendar=client.get(f"{api}/players/alpha/calendar?month=2026-01&tz=Asia/Ho_Chi_Minh").json())
            game = client.post(f"{api}/games/import-pgn", json=dict(pgn=golden.MATE)).json()
            found["game"] = client.get(f"{api}/games/{game['id']}").json()
            run = client.post(f"{api}/games/{game['id']}/analyses", json={}).json()
            found["analysis-started"] = run
            app.state.jobs.wait(run["id"])
            found["analysis"] = client.get(f"{api}/analyses/{run['id']}").json()
            found["events"] = app.state.jobs.events(run["id"], 0)
            client.post(f"{api}/saved-moves", json=dict(gameId=game["id"], ply=7, note="Mate"))
            found["saved-moves"] = client.get(f"{api}/saved-moves?gameId={game['id']}").json()
            found["golden"] = {name: client.get(f"{api}/games/{client.post(f'{api}/games/import-pgn', json=dict(pgn=pgn)).json()['id']}").json()
                               for name, (pgn, *_) in golden.GOLDEN.items()}  # the board tests replay these
            found["error"] = client.get(f"{api}/games/unknown").json()
            schema = app.openapi()
    files = {f"examples/{name}.json": steady(data) for name, data in found.items()} | {"openapi.json": schema}
    return {name: json.dumps(data, indent=2, ensure_ascii=False) + "\n" for name, data in files.items()}


if __name__ == "__main__":
    for name, text in build().items():
        path = ROOT / "contracts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        print("wrote", path.relative_to(ROOT))
