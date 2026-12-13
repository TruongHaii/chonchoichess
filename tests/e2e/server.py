"""The real app and the real Stockfish on a new database. Only Chess.com is a stand-in, so the tests repeat."""
import dataclasses
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps/api"))

import httpx  # noqa: E402
import uvicorn  # noqa: E402

from app.main import create  # noqa: E402
from app.settings import settings  # noqa: E402
from tests.conftest import ChessCom, provider_game  # noqa: E402
from tests.fixtures.golden import CASTLING, MATE, game  # noqa: E402

# Morphy against the Duke of Brunswick and Count Isouard, Paris 1858.
OPERA = game("1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 "
             "15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8#", "1-0", Termination="Alpha won by checkmate")

alpha, omega, delta = ChessCom("alpha"), ChessCom("omega"), ChessCom("delta")
alpha.add("2026-01", provider_game(1, CASTLING, "Beta", "Alpha", ("agreed", "agreed")), provider_game(2, OPERA, "Alpha", "Duke_and_Count", ("win", "checkmated")), provider_game(3, rules="chess960"))
alpha.add("2025-12", provider_game(4, end=1_765_000_000, white="Alpha", black="OldFriend"))
for month in ("2025-11", "2025-10"):
    alpha.add(month)  # the import stops after four months, so this player needs one more step
alpha.add("2025-09", provider_game(5, end=1_757_500_000, white="Alpha", black="SummerRival"))
omega.add("2026-01", provider_game(9, MATE, "Omega", "Sigma", ("win", "checkmated")))
delta.add("2026-01", provider_game(20, white="Delta", black="Winter"))
for month in ("2025-12", "2025-11", "2025-10"):
    delta.add(month)
delta.add("2025-05", provider_game(21, end=1_747_000_000, white="Delta", black="Spring", time_class="bullet"))


def chesscom(request: httpx.Request) -> httpx.Response:
    return next((one for one in (omega, delta) if f"/player/{one.name}" in request.url.path), alpha)(request)


with tempfile.TemporaryDirectory() as temp:
    # The guide answers from its templates here, so the tests repeat; tests/live/coach.py uses the real local model.
    config = dataclasses.replace(settings(), database=Path(temp) / "lab.sqlite", port=int(sys.argv[1]), web_dist=ROOT / "apps/web/dist", coach_model=None)
    uvicorn.run(create(config, transport=httpx.MockTransport(chesscom)), host="127.0.0.1", port=config.port, access_log=False, log_level="warning", timeout_graceful_shutdown=3)
