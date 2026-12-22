"""Each tactic detector on a position small enough to check by hand, and the engine check that makes it a tactic."""
import chess
import pytest

from app.tools import tactics
from app.tools.base import Context, Request
from tests.unit.test_tool_metrics import ev, line


def motifs(fen, san):
    board = chess.Board(fen)
    return {m["motif"]: m for m in tactics.detect(board, board.parse_san(san))}


@pytest.mark.parametrize("fen, san, motif, squares", [
    ("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1", "Nc7+", "fork", ["c7", "a8", "e8"]),
    ("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "Bb5", "pin", ["b5", "c6", "e8"]),
    ("q7/8/8/8/k7/8/7R/4K3 w - - 0 1", "Ra2+", "skewer", ["a2", "a4", "a8"]),
    ("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", "Ra8#", "back-rank", ["a8", "g8"]),
    ("4k3/8/8/3n4/8/8/8/3RK3 w - - 0 1", "Rxd5", "hanging-piece", ["d5"]),
    ("4k3/6r1/8/8/3N4/8/1B6/4K3 w - - 0 1", "Nf5", "discovered-attack", ["b2", "g7"]),
    ("r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4", "Qxf7#", "checkmate", ["f7", "e8"]),
])
def test_each_detector_finds_its_pattern(fen, san, motif, squares):
    found = motifs(fen, san)
    assert motif in found and found[motif]["squares"][:len(squares)] == squares


def test_quiet_moves_and_defended_captures_find_nothing():
    assert motifs(chess.STARTING_FEN, "e4") == {}
    assert "hanging-piece" not in motifs("4k3/4p3/3n4/8/8/8/8/3RK3 w - - 0 1", "Rxd6")  # the pawn takes back: a rook for a knight
    assert motifs("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1", "Bb5")["pin"]["absolute"] is True


def test_a_back_rank_threat_is_seen_before_the_mate():
    found = motifs("6k1/5ppp/8/8/8/8/8/1R4K1 w - - 0 1", "Kf1")
    assert found["back-rank"]["threat"] is True


def test_the_engine_line_decides():
    board = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    won = tactics.verify(board, ["b5c7", "e8d7", "c7a8"])
    assert won == dict(verified=True, gain=5, mate=False, proof=["Nc7+", "Kd7", "Nxa8"], defense="Kd7")
    assert tactics.verify(board, ["b5c7", "e8d7", "c7b5"])["verified"] is False  # the pattern alone is not enough
    mate = tactics.verify(chess.Board("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"), ["a1a8"])
    assert mate["mate"] is True and mate["verified"] is True


def row(ply, fen, uci, best_uci, best_pv, played_pv, drop):
    board = chess.Board(fen)
    side = "white" if board.turn else "black"
    return dict(ply=ply, side=side, uci=uci, fenBefore=fen, lossWinPct=drop, positionBefore=ev(0, depth=20),
                best=dict(uci=best_uci, pv=best_pv), played=dict(uci=uci, pv=played_pv))


def test_a_missed_fork_is_reported_with_its_proof():
    fen = "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1"
    rows = (row(1, fen, "e1e2", "b5c7", ["b5c7", "e8d7", "c7a8"], ["e1e2"], 25.0),)
    tool = tactics.Tactics()
    result = tool.run(Request(game_id="g"), Context(game=None, moves=(), review=dict(id="r", rows=rows, summary=dict(coverage=dict(total=1))),
                                                    results={}, settings=tool.metadata.settings))
    assert result.data["missed"] == dict(white=1, black=0) and result.data["events"][0]["kind"] == "missed"
    assert result.data["events"][0]["proof"] == ["Nc7+", "Kd7", "Nxa8"] and result.evidence[0].pv == ("Nc7+", "Kd7", "Nxa8")
    assert "FALSE_NEGATIVES_EXPECTED" in result.warnings
    small = tool.run(Request(game_id="g"), Context(game=None, moves=(), review=dict(id="r", rows=({**rows[0], "lossWinPct": 2.0},), summary=dict(coverage=dict(total=1))),
                                                   results={}, settings=tool.metadata.settings))
    assert small.data["events"][0]["kind"] == "alternative" and small.data["missed"]["white"] == 0


def test_counterplay_lists_what_the_opponent_can_answer():
    board = chess.Board("4k3/8/4p3/3p4/8/8/8/3RK3 w - - 0 1")
    assert tactics.counterplay(board, board.parse_san("Rxd5")) == dict(checks=[], captures=[dict(san="exd5", value=5)], undefended=["d5"], mateInOne=False)
    board = chess.Board("r5k1/5ppp/8/8/8/8/5PPP/6K1 w - - 0 1")
    found = tactics.counterplay(board, board.parse_san("Kh1"))
    assert found["mateInOne"] and "Ra1#" in found["checks"] and found["captures"] == []
    fork = chess.Board("r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1")
    assert tactics.counterplay(fork, fork.parse_san("Nc7+")) == dict(checks=[], captures=[], undefended=[], mateInOne=False)


def test_each_tactic_carries_its_counterplay():
    fen = "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1"
    rows = (row(1, fen, "e1e2", "b5c7", ["b5c7", "e8d7", "c7a8"], ["e1e2"], 25.0),)
    tool = tactics.Tactics()
    result = tool.run(Request(game_id="g"), Context(game=None, moves=(), review=dict(id="r", rows=rows, summary=dict(coverage=dict(total=1))),
                                                    results={}, settings=tool.metadata.settings))
    assert all(set(e["counterplay"]) == {"checks", "captures", "undefended", "mateInOne"} for e in result.data["events"])



@pytest.mark.parametrize("value", ["abc", -1, 101, True, None])
def test_the_tactics_threshold_is_checked_before_a_run(value):
    from app.tools.tactics import Tactics
    with pytest.raises((ValueError, TypeError)):
        Tactics().validate(dict(threshold=value))
