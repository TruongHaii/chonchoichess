"""Static features, opening, phases and endgame on positions that can be counted by hand."""
import chess
import pytest

from app.tools import features
from app.tools.base import Context, Request
from tests.unit.test_tool_metrics import ROWS, SUMMARY, ev, row


def game(moves: str, fen=chess.STARTING_FEN, result="1-0"):
    board, out = chess.Board(fen), []
    for n, san in enumerate(moves.split(), 1):
        move = board.parse_san(san)
        out.append(dict(ply=n, side="white" if board.turn else "black", san=san, uci=move.uci(), fenBefore=board.fen()))
        board.push(move)
    return dict(initialFen=fen, result=result), tuple(out)


def run(tool, moves="e4 e5", ply=None, review=None, fen=chess.STARTING_FEN, result="1-0", **settings):
    info, moves = game(moves, fen, result)
    tool = tool()
    return tool.run(Request(game_id="g", ply=ply), Context(game=info, moves=moves, review=review, results={}, settings={**tool.metadata.settings, **settings}))


def test_the_starting_position_counts_as_expected():
    found = features.features(chess.Board())
    assert found["material"] == 0
    assert {k: found["white"][k] for k in ("development", "castled", "center", "mobility", "islands", "doubled", "isolated", "passed", "kingShield", "kingAttackers")} == dict(
        development=0, castled=False, center=0, mobility=20, islands=1, doubled=0, isolated=0, passed=0, kingShield=3, kingAttackers=0)
    assert found["white"]["openFiles"] == 0 and found["black"]["mobility"] == 20
    assert features.features(chess.Board("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"))["white"]["center"] == 1  # e4 attacks d5


def test_pawn_structure_and_files():
    # White: a2, c2, c3, e4 (two isolated pawns, doubled c-pawns, islands a, c, e). Black: d5 only, passed for Black? No: e4 and c-pawns stand beside it.
    board = chess.Board("4k3/8/8/3p4/4P3/2P5/P1P5/R3K2R w - - 0 1")
    found = features.features(board)
    white, black = found["white"], found["black"]
    assert (white["islands"], white["doubled"], white["isolated"], white["passed"]) == (3, 1, 4, 1)  # a2 is passed, the others meet d5
    assert (black["islands"], black["passed"]) == (1, 0)
    assert white["openFiles"] == 1 + 3 and white["rooksOnOpenFiles"] == 1  # b, f, g, h have no pawns; the h1 rook is on an open file
    assert found["material"] == 3 + 10


def test_a_move_lists_what_it_changed():
    result = run(features.Positional, "e4 e5 Nf3", ply=3)
    assert result.data["changed"]["development"] == dict(before=0, after=1) and result.data["side"] == "white"
    assert "development" in result.data["definitions"]
    game = run(features.Positional, "e4 e5 Nf3 Nc6")
    assert set(game.data["snapshots"]) >= {"start", "final"} and len(game.data["material"]) == 5


def test_the_opening_is_named_also_after_a_transposition():
    straight = run(features.Opening, "d4 d5 Nf3")
    turned = run(features.Opening, "Nf3 d5 d4")
    assert straight.data["name"] == turned.data["name"] and straight.data["eco"] == turned.data["eco"]
    found = run(features.Opening, "e4 e5 Nf3 Nc6 Bc4 Bc5 a4 a5 h4")
    assert found.data["name"].startswith("Italian Game") and found.data["exitPly"] is not None
    assert found.data["exitMove"]["san"] == ("e4 e5 Nf3 Nc6 Bc4 Bc5 a4 a5 h4".split()[found.data["exitPly"] - 1])
    assert found.data["known"] and all(k["uci"] for k in found.data["known"])
    assert run(features.Opening, "Kd2", fen="4k3/8/8/8/8/8/8/4K3 w - - 0 1").status == "unavailable"


def test_phases_report_the_weakest_part_of_each_side():
    review = dict(id="r", rows=ROWS, summary={**SUMMARY, "phases": dict(version="phase_v1", boundaries=dict(opening=dict(**{"from": 1, "to": 2}),
                                                                                                         middlegame=dict(**{"from": 3, "to": 5}), endgame=None),
                                                                       counts=dict(opening=2, middlegame=3, endgame=0))})
    result = run(features.Phases, review=review)
    assert result.data["weakest"] == dict(white="middlegame", black="middlegame")
    assert result.data["phases"]["middlegame"]["white"]["acpl"] == 170.0 and result.data["phases"]["endgame"]["moves"] == 0


def test_endgame_conversion_uses_the_engine_estimate():
    fen = "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"  # king and pawn against king: an endgame from the start
    rows = (row(1, "Kd2", "e1d2", ev(600), ev(600)), row(2, "Kd7", "e8d7", ev(600), ev(600)))
    rows = tuple({**r, "phase": "endgame"} for r in rows)
    won = run(features.Endgame, "Kd2 Kd7", fen=fen, review=dict(id="r", rows=rows), result="1-0")
    assert (won.data["sides"]["white"]["task"], won.data["sides"]["white"]["done"], won.data["sides"]["black"]["task"]) == ("convert", True, "defend")
    drawn = run(features.Endgame, "Kd2 Kd7", fen=fen, review=dict(id="r", rows=rows), result="1/2-1/2")
    assert drawn.data["sides"]["white"]["done"] is False and drawn.data["sides"]["black"]["done"] is True and drawn.data["source"] == "engine-estimate"
    assert run(features.Endgame, "e4 e5", review=dict(id="r", rows=ROWS[:2])).reason == "NO_ENDGAME"


def test_the_board_can_show_what_each_feature_counts():
    board = chess.Board("4k3/8/8/3p4/4P3/2P5/P1P5/R3K2R w - - 0 1")
    marks, counted = features.marks(board), features.features(board)
    white = marks["white"]
    assert (white["passed"], white["isolated"], white["doubled"], white["rooksOnOpenFiles"]) == (["a2"], ["a2", "c2", "c3", "e4"], ["c2", "c3"], ["h1"])
    assert white["openFiles"] == sorted(f"{f}{r}" for f in "bfgh" for r in range(1, 9)) and white["semiOpenFiles"] == sorted(f"d{r}" for r in range(1, 9))
    assert white["center"] == ["d4", "d5"] and marks["black"]["center"] == ["e4"]  # c3 attacks d4, e4 attacks d5, d5 attacks e4
    for name in ("passed", "isolated", "rooksOnOpenFiles", "kingShield", "kingAttackers", "development"):
        for side in ("white", "black"):
            assert len(marks[side][name]) == counted[side][name], (side, name)
    shown = run(features.Positional, "e4 e5 Nf3", ply=3)
    assert shown.data["marks"]["white"]["development"] == ["f3"] and shown.data["marks"]["white"]["center"] == ["d4", "d5", "e5"]
