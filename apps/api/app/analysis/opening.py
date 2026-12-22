"""Opening lookup in the CC0 lichess-org/chess-openings dataset. Revision in data/SOURCE.json."""
from __future__ import annotations

from functools import lru_cache
import gzip
import json
from pathlib import Path

import chess

DATA = Path(__file__).parent / "data"


def key(board: chess.Board) -> str:
    """Placement, side, castling and legal en passant. Move counters are left out on purpose."""
    return board.epd(en_passant="legal")


@lru_cache
def source() -> dict:
    return json.loads((DATA / "SOURCE.json").read_text())


@lru_cache
def index() -> dict[str, tuple[str, str] | None]:
    """Every position on a known line. Named positions carry (ECO, name)."""
    table: dict[str, tuple[str, str] | None] = {}
    with gzip.open(DATA / "openings.tsv.gz", "rt", encoding="utf-8") as file:
        for row in file:
            epd, eco, name = row.rstrip("\n").split("\t")
            table[epd] = (eco, name) if eco else None
    return table


def version() -> str:
    return f"lichess-openings@{source()['revision'][:12]}"


def lookup(boards: list[chess.Board]) -> dict:
    """boards: P0..PN. Book ends at the first unknown position and never resumes."""
    empty = {"available": False, "eco": None, "name": None, "deepestPly": None, "bookPlies": 0, "exitPly": None, "source": version()}
    if boards[0].epd() != chess.Board().epd():
        return empty
    table, named, book, exit_ply = index(), None, 0, None
    for ply, board in enumerate(boards[1:], 1):
        position = key(board)
        if position in table and exit_ply is None:
            book = ply
        elif exit_ply is None:
            exit_ply = ply
        if table.get(position):  # a later transposition into a named line still names the game
            named = (ply, *table[position])
    return {**empty, "available": True, "eco": named and named[1], "name": named and named[2],
            "deepestPly": named and named[0], "bookPlies": book, "exitPly": exit_ply}
