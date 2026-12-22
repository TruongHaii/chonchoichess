"""Time and memory of reviews with 20, 80 and 160 half-moves. Prints a Markdown table."""
import io
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time

import chess
import chess.engine
import chess.pgn

from server import Server, find_engine, memory


def self_play(plies: int, seed: int = 0) -> str:
    """Stockfish against itself with a fixed node budget and one thread, so the games are the same each time."""
    opening = [["e4", "e5", "Nf3", "Nc6", "Bb5"], ["d4", "d5", "c4", "e6", "Nc3"], ["c4", "e5", "Nc3", "Nf6", "g3"], ["e4", "c5", "Nf3", "d6", "d4"]][seed]
    with chess.engine.SimpleEngine.popen_uci(find_engine()) as engine:
        engine.configure(dict(Threads=1, Hash=16))
        game = chess.pgn.Game(dict(Event="Benchmark", White="A", Black="B", Result="1/2-1/2"))
        node = game
        for san in opening:
            node = node.add_main_variation(node.board().parse_san(san))
        while node.ply() < plies:
            board = node.board()
            if board.is_game_over(claim_draw=False):
                return self_play(plies, seed + 1)
            options = engine.analyse(board, chess.engine.Limit(nodes=4000), multipv=3)
            calm = [o["pv"][0] for o in options if o["score"].relative.score(mate_score=10000) > options[0]["score"].relative.score(mate_score=10000) - 60 and not board.is_capture(o["pv"][0])]
            node = node.add_main_variation((calm or [options[0]["pv"][0]])[0])
    out = io.StringIO()
    print(game, file=out)
    return out.getvalue()


cpu = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip() or platform.processor()
rows = []
with tempfile.TemporaryDirectory() as temp:
    app = Server(Path(temp) / "lab.sqlite")
    version = app.call("GET", "/health")["engine"]["version"]
    for plies in (20, 80, 160):
        game = app.call("POST", "/games/import-pgn", dict(pgn=self_play(plies)))["id"]
        assert len(app.call("GET", f"/games/{game}")["moves"]) == plies
        for preset in ("quick", "standard"):
            peak = dict(app=0, engine=0)

            def watch():
                peak["app"] = max(peak["app"], *memory([app.process.pid]))
                engines = app.engines()
                sizes = dict(zip(engines, memory(engines)))
                # Only an engine that still holds its lock after the reading was the process that `ps` saw.
                peak["engine"] = max([peak["engine"], *(size for pid, size in sizes.items() if pid in app.engines())])

            begin = time.time()
            _, run = app.review(game, preset, watch=watch)
            seconds = time.time() - begin
            assert run["status"] == "completed" and len(run["moves"]) == plies, run["errorCode"]
            begin = time.time()
            assert app.call("POST", f"/games/{game}/analyses", dict(preset=preset))["cacheHit"]
            app.call("GET", f"/analyses/{run['id']}")
            rows.append(f"| {plies} | {preset} | {seconds:.1f} s | {seconds / plies:.2f} s | {(time.time() - begin) * 1000:.0f} ms | {peak['app'] / 1024:.0f} MB | {peak['engine'] / 1024:.0f} MB |")
            print(rows[-1], file=sys.stderr, flush=True)
    app.stop()
print(f"{cpu}, {platform.platform()}, Python {platform.python_version()}, {version}, 2 threads, 128 MB hash.\n")
print("| Half-moves | Level | Cold | Per half-move | From the cache | Peak memory, app | Peak memory, Stockfish |\n|---|---|---|---|---|---|---|")
print("\n".join(rows))
