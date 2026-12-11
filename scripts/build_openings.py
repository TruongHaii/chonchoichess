#!/usr/bin/env python3
"""Rebuild the opening index from the pinned CC0 dataset revision. Needs network and the API venv."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import urllib.request

import chess
import chess.pgn

REVISION = "48a8c0e733facfdc9a3723fe882e51ec28014074"
URL = "https://raw.githubusercontent.com/lichess-org/chess-openings/{}/{}.tsv"
OUT = Path(__file__).resolve().parents[1] / "apps/api/app/analysis/data"


def main() -> None:
    table, hashes, lines = {}, {}, 0
    for name in "abcde":
        raw = urllib.request.urlopen(URL.format(REVISION, name), timeout=30).read()
        hashes[name + ".tsv"] = hashlib.sha256(raw).hexdigest()
        header, *rows = raw.decode().splitlines()
        assert header.split("\t")[:3] == ["eco", "name", "pgn"], header
        for row in rows:
            eco, title, pgn = row.split("\t")[:3]
            board = chess.pgn.read_game(io.StringIO(pgn)).end().board()
            replay, lines = chess.Board(), lines + 1
            for move in board.move_stack:
                replay.push(move)
                table.setdefault(replay.epd(en_passant="legal"), ("", ""))
            table[replay.epd(en_passant="legal")] = (eco, title)
    OUT.mkdir(parents=True, exist_ok=True)
    body = "".join(f"{epd}\t{eco}\t{title}\n" for epd, (eco, title) in sorted(table.items()))
    (OUT / "openings.tsv.gz").write_bytes(gzip.compress(body.encode(), mtime=0))
    (OUT / "SOURCE.json").write_text(json.dumps(dict(
        dataset="lichess-org/chess-openings", license="CC0-1.0", revision=REVISION, sha256=hashes, lines=lines, positions=len(table)), indent=2) + "\n")
    print(lines, "lines,", len(table), "positions")


if __name__ == "__main__":
    main()
