"""The review pipeline with controlled engine values: which search decides what, and when a label is refused."""
import dataclasses

import chess
import pytest

from app.analysis import pipeline
from app.analysis.engine import Budget, EngineFailed, Line, Search, legal
from app.analysis.scoring import Eval
from app.services import pgn
from tests.fixtures import golden


class Table:
    """Scores per (position, move). `deep` values are used for budgets above the preset."""

    def __init__(self, scores, deep=None, fail=()):
        self.scores, self.deep, self.fail, self.calls, self.starts = scores, deep or {}, set(fail), [], 0

    def start(self):
        self.starts += 1

    def score(self, board, move, budget):
        key = (board.epd(), move.uci())
        if budget.depth > 18 and key in self.deep:
            return self.deep[key]
        board.push(move)
        after = board.epd()
        board.pop()
        return self.scores.get(key, self.scores.get(after, -400 if board.turn else 400))

    def search(self, board, budget, multipv=1, root=None, cancelled=None):
        self.calls.append((board.ply(), budget, multipv, root and [m.uci() for m in root]))
        if len(self.calls) in self.fail:
            raise EngineFailed("scripted")
        rows = [(m, self.score(board, m, budget)) for m in (root or board.legal_moves)]
        sign = 1 if board.turn else -1
        worth = lambda s: s if isinstance(s, int) else s.whiteCp if s.kind == "cp" else (10000 - abs(s.mateWhite)) * (1 if s.mateWhite > 0 else -1)
        rows.sort(key=lambda r: (-sign * worth(r[1]), r[0].uci()))
        lines = tuple(Line(m, s if isinstance(s, Eval) else Eval("cp", whiteCp=s, depth=budget.depth), (m,)) for m, s in rows[:multipv])
        return Search(lines, budget.depth, 1, 1, budget.depth)


def review(text, engine, preset="standard"):
    parsed = pgn.parse(text)
    run = pipeline.Review(engine, pipeline.PRESETS[preset], parsed)
    rows = list(run.run())
    return rows, pipeline.summarize(rows, len(parsed.moves), run.opening, run.phases)


def start(moves: str):
    board = chess.Board()
    for move in moves.split():
        board.push_san(move)
    return board


def test_played_move_outside_the_list_gets_its_own_search_at_the_same_budget():
    engine = Table({})
    rows, _ = review(golden.game("1. a3 a6", "1-0"), engine)
    root = [c for c in engine.calls if c[0] == 0]
    assert root[0] == (0, Budget(18, 10.0), 3, None)
    assert ("a2a3" in {c["uci"] for c in rows[0]["candidates"]}) or root[1] == (0, Budget(18, 10.0), 1, ["a2a3"])


def test_root_loss_and_position_loss_are_separate():
    """e4 is best at the root by 20 cp, while the search after it sees 90 cp less."""
    first = chess.Board()
    scores = {(first.epd(), "e2e4"): 50, (first.epd(), "d2d4"): 30}
    after = start("e4")
    scores |= {(after.epd(), m.uci()): -40 if m.uci() == "h7h5" else 200 for m in after.legal_moves}
    rows, _ = review(golden.game("1. e4 h5", "1-0"), Table(scores))
    move = rows[0]
    assert (move["lossCp"], move["lossWinPct"], move["classification"]) == (0, 0.0, "book")
    assert move["positionBefore"]["whiteCp"] == 50 and move["positionAfter"]["whiteCp"] == -40
    assert 0 < move["accuracy"] < 100 and move["best"]["eval"]["whiteCp"] == move["played"]["eval"]["whiteCp"] == 50


def test_stronger_restricted_result_is_compared_again_not_trusted():
    """The wide search says d4 is best with +30. Alone, a3 shows +60. One common higher budget decides."""
    first = chess.Board()
    scores = {(first.epd(), m.uci()): 30 if m.uci() in ("d2d4", "e2e4", "c2c4") else 0 for m in first.legal_moves}

    class Noisy(Table):
        def search(self, board, budget, multipv=1, root=None, cancelled=None):
            if board.ply() == 0 and root and len(root) == 1:
                self.calls.append((0, budget, multipv, [m.uci() for m in root]))
                return Search((Line(root[0], Eval("cp", whiteCp=60), tuple(root)),), 18, 1, 1, 18)
            return super().search(board, budget, multipv, root, cancelled)
    for verdict, top in ((45, True), (10, False)):
        engine = Noisy(scores, {(first.epd(), "a2a3"): verdict})
        rows, _ = review(golden.game("1. a3 a6", "1-0"), engine)
        again = [c for c in engine.calls if c[0] == 0 and c[3] and len(c[3]) >= 2]
        # the three candidates of the wide search and the played move, all at one budget
        assert len(again) == 1 and again[0][:3] == (0, Budget(20, 20.0), 4) and again[0][3][1] == "a2a3"
        assert (rows[0]["best"]["uci"] == "a2a3") is top
        assert rows[0]["played"]["eval"]["whiteCp"] == verdict
        assert [s["kind"] for s in rows[0]["evidence"]["searches"]] == ["root", "played", "comparison"]


class Slow(Table):
    """The time limit ends wide searches at `wide`. A narrow search gets as deep as it was told to, or to `narrow`."""

    def __init__(self, scores, wide, narrow=99, pair=99):
        super().__init__(scores)
        self.wide, self.narrow, self.pair = wide, narrow, pair

    def search(self, board, budget, multipv=1, root=None, cancelled=None):
        found = super().search(board, budget, multipv, root, cancelled)
        depth = min(budget.depth, self.wide if not root else self.narrow if len(root) == 1 else self.pair)
        late = lambda n: depth - 1 if root and len(root) >= 2 and n and depth < budget.depth else depth  # the limit came between two lines
        lines = tuple(dataclasses.replace(line, eval=dataclasses.replace(line.eval, depth=late(n))) for n, line in enumerate(found.lines))
        return Search(lines, depth, 1, 1, budget.depth)


@pytest.mark.parametrize("wide, narrow, pair, kinds, depth", [
    (13, 99, 99, ["root", "played"], 13),                # alone, the played move is searched as deep as the others came
    (18, 12, 99, ["root", "played", "comparison"], 12),  # it did not get there, so both are searched at what both can reach
    (18, 12, 10, ["root", "played", "comparison", "comparison"], 9)])
def test_best_and_played_move_are_judged_at_one_depth(wide, narrow, pair, kinds, depth):
    first = chess.Board()
    scores = {(first.epd(), m.uci()): 30 if m.uci() in ("d2d4", "e2e4", "c2c4") else 0 for m in first.legal_moves}
    rows, _ = review(golden.game("1. a3 a6", "1-0"), Slow(scores, wide, narrow, pair))
    row = rows[0]
    assert [s["kind"] for s in row["evidence"]["searches"]] == kinds
    assert row["best"]["eval"]["depth"] == row["played"]["eval"]["depth"] == depth and row["best"]["uci"] != "a2a3"
    assert row["classification"] and "UNSTABLE_SEARCH" not in row["reasonCodes"]


def test_a_runner_up_from_another_depth_proves_no_gap():
    """Only h4 holds, but the second line came from a shallower part of the search. That gap is no evidence for Great."""
    board = start("f3 e5")
    scores = {(board.epd(), m.uci()): 0 if m.uci() == "h2h4" else -600 for m in board.legal_moves}

    class Late(Table):
        def search(self, board, budget, multipv=1, root=None, cancelled=None):
            found = super().search(board, budget, multipv, root, cancelled)
            return dataclasses.replace(found, lines=tuple(dataclasses.replace(line, eval=dataclasses.replace(line.eval, depth=budget.depth - (n > 0))) for n, line in enumerate(found.lines)))
    rows, _ = review(golden.game("1. f3 e5 2. h4 a6", "1-0"), Late(scores))
    assert rows[2]["classification"] == "best" and rows[2]["evidence"]["secondGap"] is None


def test_moves_that_never_reach_one_depth_get_no_label():
    first = chess.Board()

    class Uneven(Slow):
        def search(self, board, budget, multipv=1, root=None, cancelled=None):
            found = super().search(board, budget, multipv, root, cancelled)
            if not root or len(root) < 2:
                return found
            return dataclasses.replace(found, lines=tuple(dataclasses.replace(line, eval=dataclasses.replace(line.eval, depth=9 - n)) for n, line in enumerate(found.lines)))
    scores = {(first.epd(), m.uci()): 30 if m.uci() in ("d2d4", "e2e4", "c2c4") else 0 for m in first.legal_moves}
    rows, _ = review(golden.game("1. a3 a6", "1-0"), Uneven(scores, 18, 12))
    assert rows[0]["classification"] is None and rows[0]["reasonCodes"] == ["UNSTABLE_SEARCH"]
    assert rows[0]["lossCp"] is None and rows[0]["lossWinPct"] is None  # and nothing of it goes into the average


GAP = "1. f3 e5 2. g4 Qh4#"


def test_great_needs_a_second_look():
    """Only one move keeps the balance. The label stays only while a deeper search agrees."""
    board = start("f3 e5")
    scores = {(board.epd(), m.uci()): 0 if m.uci() == "h2h4" else -600 for m in board.legal_moves}
    text = golden.game("1. f3 e5 2. h4 a6", "1-0")
    rows, _ = review(text, Table(scores))
    assert (rows[2]["classification"], rows[2]["reasonCodes"], rows[2]["confidence"]) == ("great", ["ONLY_RESOURCE", "ROOT_BEST"], "high")
    assert rows[2]["evidence"]["secondGap"] > 15 and rows[2]["evidence"]["confirmation"]["searches"][0]["targetDepth"] == 22
    rows, _ = review(text, Table(scores, {(board.epd(), m.uci()): -20 for m in board.legal_moves if m.uci() != "h2h4"}))
    assert rows[2]["classification"] == "best"


def test_allowed_mate_and_checkmate():
    board = start("f3 e5")
    scores = {(board.epd(), "g2g4"): Eval("mate", mateWhite=-1), (board.epd(), "e2e4"): 0}
    final = start("f3 e5 g4")
    scores |= {(final.epd(), "d8h4"): Eval("mate", mateWhite=-1)}
    rows, summary = review(golden.game(GAP, "0-1"), Table(scores))
    assert rows[2]["classification"] == "blunder" and "ALLOWED_MATE" in rows[2]["reasonCodes"] and rows[2]["lossCp"] is None
    assert rows[3]["positionAfter"] == {**rows[3]["positionAfter"], "kind": "terminal", "terminal": "black_win", "whiteCp": None, "mateWhite": None}
    assert rows[3]["played"]["eval"]["mateWhite"] == -1 and rows[3]["accuracy"] == 100
    assert rows[3]["classification"] == "book"  # Fool's mate is a named line, and it loses nothing
    assert summary["black"]["counts"]["blunder"] == 0 and summary["white"]["counts"]["blunder"] == 1


def test_sacrifice_label_needs_a_sound_acceptance_line():
    """Legal's mate: 5. Nxe5 leaves the queen. With a good line after ...Bxd1 it is sound, with a bad one it is not."""
    text = golden.game("1. e4 e5 2. Nf3 d6 3. Bc4 Bg4 4. Nc3 g6 5. Nxe5 Bxd1 6. Bxf7+ Ke7 7. Nd5#", "1-0")
    board = start("e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6")
    accepted = start("e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6 Nxe5 Bxd1")
    base = {(board.epd(), "f3e5"): 250, **{(board.epd(), m.uci()): 20 for m in board.legal_moves if m.uci() != "f3e5"}}
    knight = start("e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6 Nxe5 dxe5")
    base[(knight.epd(), "d1g4")] = 250  # the other capture is answered by Qxg4

    class Lines(Table):
        good = True

        def search(self, position, budget, multipv=1, root=None, cancelled=None):
            found = super().search(position, budget, multipv, root, cancelled)
            if position.epd() == accepted.epd():
                line = [chess.Move.from_uci(u) for u in ("c4f7", "e8e7", "c3d5")]
                score = Eval("mate", mateWhite=2) if self.good else Eval("cp", whiteCp=-700)
                return Search((Line(line[0], score, tuple(line)),), 18, 1, 1, 18)
            return found
    rows, _ = review(text, Lines(base))
    move = rows[8]
    assert (move["san"], move["classification"], move["reasonCodes"]) == ("Nxe5", "brilliant", ["SOUND_SACRIFICE", "ROOT_BEST"])
    proof = move["evidence"]["sacrifice"]
    assert proof["san"] == ["Bxd1", "Bxf7+", "Ke7", "Nd5#"] and proof["materialDelta"][0] < -2
    engine = Lines(base)
    engine.good = False
    rows, _ = review(text, engine)
    assert rows[8]["classification"] == "great" and rows[8]["evidence"]["sacrifice"] is None and "sacrifice" not in rows[8]["flags"]
    del base[(knight.epd(), "d1g4")]  # one bad branch is enough to lose the label
    assert review(text, Lines(base))[0][8]["classification"] == "great"


def test_failed_search_is_retried_once_then_left_open():
    rows, summary = review(golden.game("1. e4 e5 2. Nf3 Nc6", "1-0"), Table({}, fail=(1,)))
    assert all(r["classification"] for r in rows) and not summary["provisional"]
    rows, summary = review(golden.game("1. e4 e5 2. Nf3 Nc6", "1-0"), Table({}, fail=(1, 2)))
    assert rows[0]["classification"] is None and rows[0]["reasonCodes"] == ["EVALUATION_UNAVAILABLE"]
    assert rows[0]["positionBefore"]["kind"] == "unavailable" and rows[0]["positionBefore"]["whiteCp"] is None and rows[0]["accuracy"] is None
    assert (summary["provisional"], summary["white"]["pending"], summary["coverage"]) == (True, 1, dict(analyzed=4, scored=3, total=4))
    with pytest.raises(EngineFailed):
        review(golden.game("1. e4 e5 2. Nf3 Nc6", "1-0"), Table({}, fail=range(1, 50)))


@pytest.mark.parametrize("name", golden.GOLDEN)
def test_counts_and_ranges_for_every_golden_game(name):
    from tests.conftest import ScriptedEngine
    text, plies, *_ = golden.GOLDEN[name]
    rows, summary = review(text, ScriptedEngine(), "quick")
    assert len(rows) == plies and not summary["provisional"]
    for side in ("white", "black"):
        mine = [r for r in rows if r["side"] == side]
        part = summary[side]
        assert sum(part["counts"].values()) + part["pending"] == part["moves"] == len(mine)
        assert part["accuracy"] is None or 0 <= part["accuracy"] <= 100
        assert {p for p, v in part["phases"].items() if v is not None} == {r["phase"] for r in mine if r["accuracy"] is not None}
        assert part["performance"] == dict(available=False, reason="NO_CALIBRATED_MODEL", low=None, high=None, modelVersion=None, sampleSize=None)
    for before, after in zip(rows, rows[1:]):
        assert before["positionAfter"] == after["positionBefore"]


def test_resignation_keeps_the_evaluation_and_repetition_is_a_draw():
    from tests.conftest import ScriptedEngine
    rows, _ = review(golden.RESIGNED, ScriptedEngine())
    assert rows[-1]["positionAfter"]["kind"] == "cp"
    rows, _ = review(golden.REPETITION, ScriptedEngine())
    assert rows[-1]["positionAfter"]["terminal"] == "draw" and rows[-2]["positionAfter"]["kind"] == "cp"


def test_illegal_engine_lines_are_cut():
    board = chess.Board()
    moves = [chess.Move.from_uci(u) for u in ("e2e4", "e7e5", "e4e5", "a7a6")]
    assert [m.uci() for m in legal(board, moves)] == ["e2e4", "e7e5"]
    assert legal(board, [chess.Move.from_uci("e2e5")]) == ()


def test_a_comparison_of_two_moves_does_not_hide_the_third():
    """d4 +60 and e4 +55 in the wide search. Alone, a3 shows +90 and then beats d4 by far, but e4 is still close to it.
    e4 is part of the comparison, so it is judged at the same depth and its small gap gives no Great."""
    first = chess.Board()
    scores = {(first.epd(), m.uci()): {"d2d4": 60, "e2e4": 55, "g1f3": 20, "a2a3": 0}.get(m.uci(), 10) for m in first.legal_moves}

    class Noisy(Table):
        def search(self, board, budget, multipv=1, root=None, cancelled=None):
            if board.ply() == 0 and root and len(root) == 1:
                return Search((Line(root[0], Eval("cp", whiteCp=90), tuple(root)),), 18, 1, 1, 18)
            return super().search(board, budget, multipv, root, cancelled)
    rows, _ = review(golden.game("1. a3 a6", "1-0"), Noisy(scores, {(first.epd(), "a2a3"): 70, (first.epd(), "d2d4"): -300}))
    assert rows[0]["best"]["uci"] == "a2a3"
    assert [c["uci"] for c in rows[0]["candidates"]][:2] == ["a2a3", "e2e4"]
    assert 0 < rows[0]["evidence"]["secondGap"] < 15 and rows[0]["classification"] != "great"


def test_great_needs_an_exact_second_move():
    """A score that is only a limit does not prove that the other move is bad."""
    def with_bound(bound):
        class Bounded(Table):
            def search(self, board, budget, multipv=1, root=None, cancelled=None):
                found = super().search(board, budget, multipv, root, cancelled)
                if multipv < 2 or len(found.lines) < 2 or board.ply() != 2:
                    return found
                first, second, *rest = found.lines
                return dataclasses.replace(found, lines=(first, dataclasses.replace(second, eval=dataclasses.replace(second.eval, bound=bound)), *rest))
        board = start("f3 e5")
        scores = {(board.epd(), m.uci()): 0 if m.uci() == "h2h4" else -600 for m in board.legal_moves}
        return review(golden.game("1. f3 e5 2. h4 a6", "1-0"), Bounded(scores))[0][2]
    assert with_bound("exact-or-unspecified")["classification"] == "great"
    open_gap = with_bound("lower")
    assert open_gap["classification"] == "best" and open_gap["evidence"]["secondGap"] is None


def test_a_game_that_went_on_after_an_automatic_draw_is_reviewed_to_its_end():
    """Chess.com and old tournaments do not end every game where the rules of today would."""
    from tests.conftest import ScriptedEngine
    text = golden.game("1. Kd2 Kd7 2. Rh2 Kd6", "1/2-1/2", SetUp="1", FEN="4k3/8/8/8/8/8/8/4K2R w - - 149 120")
    rows, summary = review(text, ScriptedEngine())
    assert [r["positionAfter"]["kind"] for r in rows] == ["cp", "cp", "cp", "terminal"]
    assert all(r["classification"] for r in rows) and not summary["provisional"]


def test_a_played_move_that_beats_the_best_is_compared_with_every_candidate():
    """d4 +60, e4 +55 in the wide search; a3 alone +90. At the common budget a3 beats d4, but e4 beats a3."""
    first = chess.Board()
    scores = {(first.epd(), m.uci()): {"d2d4": 60, "e2e4": 55, "g1f3": 20, "a2a3": 0}.get(m.uci(), 10) for m in first.legal_moves}

    class Noisy(Table):
        def search(self, board, budget, multipv=1, root=None, cancelled=None):
            if board.ply() == 0 and root and len(root) == 1:
                return Search((Line(root[0], Eval("cp", whiteCp=90), tuple(root)),), 18, 1, 1, 18)
            return super().search(board, budget, multipv, root, cancelled)
    rows, _ = review(golden.game("1. a3 a6", "1-0"), Noisy(scores, {(first.epd(), "a2a3"): 70, (first.epd(), "d2d4"): -300, (first.epd(), "e2e4"): 200}))
    move = rows[0]
    assert move["best"]["uci"] == "e2e4" and move["played"]["uci"] == "a2a3"
    assert move["lossWinPct"] > 0 and move["classification"] not in ("best", "great", "brilliant")
