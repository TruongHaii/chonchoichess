"""Optional engines and tables: LCZero, Maia (networks that LCZero runs) and Syzygy endgame tables.

None of them is needed. Each one is found through settings, says why it is missing and is opened only for one tool run.
Setup steps: docs/analysis/optional-engines.md.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import math
from pathlib import Path
import re

import chess
import chess.engine
import chess.syzygy

MAIA = re.compile(r"maia-(\d{4})\.pb(\.gz)?")
VERBOSE = re.compile(r"^([a-h][1-8][a-h][1-8][qrbn]?)\s+\(\s*\d+\s*\).*?\(P:\s*([\d.]+)%\)")
RESULTS = {2: "win", 1: "cursed-win", 0: "draw", -1: "blessed-loss", -2: "loss"}


@lru_cache(maxsize=16)
def _digest(path: str, size: int, changed: int) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def digest(path: Path) -> str:
    info = path.stat()
    return _digest(str(path), info.st_size, info.st_mtime_ns)


def maia_nets(folder: Path | None) -> dict[int, Path]:
    """Maia networks by rating level, from their published file names."""
    if not folder or not folder.is_dir():
        return {}
    return {int(m[1]): p for p in sorted(folder.iterdir()) if (m := MAIA.fullmatch(p.name))}


def table_files(folders: tuple[Path, ...]) -> list[Path]:
    return [p for folder in folders if folder.is_dir() for p in folder.iterdir() if p.suffix == ".rtbw"]


def table_pieces(files: list[Path]) -> int:
    """KQvK.rtbw holds three pieces. The largest table says how far probes can go."""
    return max((len(p.stem.replace("v", "")) for p in files), default=0)


def _castling(board: chess.Board, uci: str) -> chess.Move | None:
    """LCZero may write castling as king takes rook (e1h1). Turn it into the usual move."""
    try:
        return board.parse_uci(uci)  # also turns e1h1 into e1g1 outside Chess960
    except ValueError:
        return None


class Lc0:
    """One LCZero process with one network, for one tool run."""

    def __init__(self, binary: str, weights: Path, seconds: float = 30.0):
        self.binary, self.weights, self.seconds, self.engine = binary, weights, seconds, None

    def __enter__(self) -> "Lc0":
        self.engine = chess.engine.SimpleEngine.popen_uci([self.binary, f"--weights={self.weights}"], timeout=self.seconds)
        return self

    def __exit__(self, *error) -> None:
        try:
            self.engine.quit()
        except Exception:
            self.engine.close()

    @property
    def name(self) -> str:
        return self.engine.id.get("name", "lc0")

    def search(self, board: chess.Board, nodes: int) -> dict:
        """Best move, centipawns and WDL from White's side, as LCZero reports them after `nodes` nodes."""
        info = self.engine.analyse(board, chess.engine.Limit(nodes=nodes, time=self.seconds))
        pv = info.get("pv") or []
        score, wdl = info.get("score"), info.get("wdl")
        white = score.white() if score else None
        line, sans = board.copy(stack=False), []
        for move in pv[:8]:
            sans.append(line.san(move))
            line.push(move)
        return dict(best=pv[0].uci() if pv else None, san=sans[0] if sans else None, pv=sans,
                    cp=white.score() if white and not white.is_mate() else None, mate=white.mate() if white and white.is_mate() else None,
                    wdl=[(w := wdl.white()).wins, w.draws, w.losses] if wdl else None, nodes=info.get("nodes"))

    def policy(self, board: chess.Board) -> dict[str, float]:
        """The network's probability for every legal move, from one node with VerboseMoveStats. Maia is used this way."""
        self.engine.configure({"VerboseMoveStats": True})
        found: dict[str, float] = {}
        with self.engine.analysis(board, chess.engine.Limit(nodes=1, time=self.seconds)) as search:
            for info in search:
                if (match := VERBOSE.match(info.get("string", ""))) and (move := _castling(board, match[1])):
                    found[move.uci()] = float(match[2]) / 100
        total = sum(found.values())
        return {uci: p / total for uci, p in found.items()} if total else {}


def entropy(policy: dict[str, float]) -> float:
    return -sum(p * math.log2(p) for p in policy.values() if p > 0)


class Tables:
    """Syzygy WDL and DTZ tables in one or more folders."""

    def __init__(self, folders: tuple[Path, ...]):
        found = [f for f in folders if f.is_dir()]
        self.files = table_files(tuple(found))
        self.pieces = table_pieces(self.files)
        self.base = chess.syzygy.open_tablebase(str(found[0]))
        for folder in found[1:]:
            self.base.add_directory(str(folder))

    def __enter__(self) -> "Tables":
        return self

    def __exit__(self, *error) -> None:
        self.base.close()

    def probe(self, board: chess.Board) -> dict | None:
        """The theoretical result for the side to move, or None when the tables do not cover the position."""
        if board.castling_rights or chess.popcount(board.occupied) > self.pieces:
            return None
        try:
            wdl = self.base.probe_wdl(board)
            dtz = self.base.probe_dtz(board)
        except KeyError:  # a missing table, or a position the tables leave out
            return None
        return dict(wdl=wdl, dtz=dtz)
