"""The review tools on hand-made reviews, so every number can be checked by hand."""
import pytest

from app.tools import metrics
from app.tools.base import Context, Request


def ev(cp=None, mate=None, wdl=None, depth=18, terminal=None):
    kind = "terminal" if terminal else "mate" if mate is not None else "cp"
    return dict(kind=kind, whiteCp=cp, mateWhite=mate, terminal=terminal, depth=depth, nodes=1000, bound="exact-or-unspecified", source="stockfish", reason=None, wdl=wdl)


def line(rank, uci, san, value, pv=None):
    return dict(rank=rank, uci=uci, san=san, eval=value, pv=[uci], pvSan=pv or [san])


def row(ply, san, uci, before, after, loss=None, drop=None, accuracy=None, phase="opening", candidates=(), played=None):
    side = "white" if ply % 2 else "black"
    best = candidates[0] if candidates else None
    return dict(ply=ply, side=side, san=san, uci=uci, fenBefore="fen", fenAfter="fen", positionBefore=before, positionAfter=after, best=best,
                played=played or dict(uci=uci, san=san, eval=after, pv=[uci], pvSan=[san]), candidates=list(candidates), lossCp=loss, lossWinPct=drop,
                accuracy=accuracy, classification=None, reasonCodes=[], flags=[], phase=phase, book=False, confidence="high", evidence={})


ROWS = (
    row(1, "e4", "e2e4", ev(20, wdl=[60, 900, 40]), ev(30, wdl=[70, 900, 30]), 0, 0.0, 100.0, candidates=[line(1, "e2e4", "e4", ev(30)), line(2, "d2d4", "d4", ev(25))]),
    row(2, "f6", "f7f6", ev(30, wdl=[70, 900, 30]), ev(120, wdl=[300, 650, 50]), 90, 8.0, 70.0, candidates=[line(1, "e7e5", "e5", ev(30)), line(2, "c7c5", "c5", ev(40))]),
    row(3, "a3", "a2a3", ev(120, wdl=[300, 650, 50]), ev(-50, wdl=[20, 800, 180]), 170, 15.5, 40.0, phase="middlegame",
        candidates=[line(1, "d1h5", "Qh5", ev(120)), line(2, "d2d4", "d4", ev(100))]),
    row(4, "g5", "g7g5", ev(-50, wdl=[20, 800, 180]), ev(mate=1), None, 60.0, 0.0, phase="middlegame", candidates=[line(1, "e7e5", "e5", ev(-50))]),
    row(5, "Qh5#", "d1h5", ev(mate=1), ev(terminal="white_win"), None, 0.0, 100.0, phase="middlegame", candidates=[line(1, "d1h5", "Qh5#", ev(mate=1))]),
)
SUMMARY = dict(provisional=False, coverage=dict(analyzed=5, scored=5, total=5),
               white=dict(accuracy=80.0, moves=3, phases=dict(opening=100.0, middlegame=70.0, endgame=None)),
               black=dict(accuracy=35.0, moves=2, phases=dict(opening=70.0, middlegame=0.0, endgame=None)))


def context(rows=ROWS, **settings):
    review = dict(id="r1", preset="standard", versions=dict(accuracy="public_formula_v1"), profile=dict(multipv=3), engine={}, summary=SUMMARY, rows=rows)
    return Context(game=None, moves=(), review=review, results={}, settings=settings)


def run(tool, ply=None, rows=ROWS, **settings):
    tool = tool()
    return tool.run(Request(game_id="g", ply=ply), context(rows, **{**tool.metadata.settings, **settings}))


def metric(result, name):
    return next(m.value for m in result.metrics if m.name == name)


def test_centipawn_loss_compares_only_centipawns_and_counts_mates_apart():
    result = run(metrics.CentipawnLoss)
    assert metric(result, "acpl.white") == 85.0 and metric(result, "acpl.black") == 90.0  # (0 + 170) / 2, and g5 is a mate change, no number
    black = result.data["sides"]["black"]
    assert black["measured"] == 1 and black["mateChanges"] == 1 and black["phases"] == dict(opening=90.0, middlegame=None, endgame=None)
    assert [w["ply"] for w in result.data["worst"]] == [3, 2] and result.data["worst"][0]["best"] == "Qh5"
    assert [b["count"] for b in result.data["sides"]["white"]["buckets"]] == [1, 0, 0, 0, 1, 0, 0]
    move = run(metrics.CentipawnLoss, ply=4)
    assert move.status == "partial" and move.reason == "NOT_CENTIPAWNS" and move.data["mate"] == "allowed-mate"


def test_win_chance_is_shown_for_the_mover():
    result = run(metrics.WinChance, ply=2)
    assert result.data["before"] == pytest.approx(100 - 52.8, abs=.1) and result.data["after"] == pytest.approx(100 - 60.9, abs=.1) and result.data["loss"] == 8.0
    game = run(metrics.WinChance)
    assert [p["ply"] for p in game.data["white"]] == [0, 1, 2, 3, 4, 5] and game.data["white"][-1]["value"] == 100.0
    assert game.data["drops"][0]["ply"] == 4 and metric(game, "biggestDrop.black") == 60.0


def test_accuracy_reports_the_stored_scores_and_their_algorithm():
    result = run(metrics.Accuracy)
    assert metric(result, "accuracy.white") == 80.0 and result.data["algorithm"] == "public_formula_v1"
    assert sum(b["count"] for b in result.data["sides"]["white"]["spread"]) == 3 and result.data["sides"]["white"]["spread"][-1]["count"] == 2


def test_candidate_lines_include_the_played_move_also_outside_the_top_lines():
    result = run(metrics.CandidateLines, ply=3)
    assert [l["san"] for l in result.data["lines"]] == ["Qh5", "d4"] and result.data["played"]["rank"] is None and result.data["played"]["san"] == "a3"
    assert result.data["played"]["gap"] == pytest.approx(60.9 - 45.4, abs=.2) and metric(result, "playedRank") is None
    top = run(metrics.CandidateLines, ply=1)
    assert top.data["played"]["rank"] == 1 and top.data["lines"][1]["gap"] > 0
    assert run(metrics.CandidateLines).data["ranks"] == dict(white={"1": 2, "outside": 1}, black={"outside": 2})


def test_critical_moments_group_neighbours_and_count_every_mate_change():
    result = run(metrics.CriticalMoments)
    moments = result.data["moments"]
    assert len(moments) == 1 and moments[0]["ply"] == 4 and moments[0]["plies"] == [3, 4] and moments[0]["mate"] == "allowed-mate"
    apart = run(metrics.CriticalMoments, threshold=5.0)
    assert apart.data["moments"][0]["plies"] == [2, 3, 4]  # one moment, not three
    assert [m["ply"] for m in run(metrics.CriticalMoments, threshold=99.0).data["moments"]] == [4]  # a mate change always counts


def test_a_missed_chance_follows_an_opponents_mistake():
    rows = (ROWS[0], {**ROWS[1], "lossWinPct": 20.0}, ROWS[2])  # Black drops 20, White answers with a drop of 15.5
    moment, = run(metrics.CriticalMoments, rows=rows).data["moments"]
    assert moment["kind"] == "missed-chance" and moment["missedPly"] == 3 and moment["plies"] == [2, 3]


def test_expected_points_compare_the_best_and_the_played_move_at_one_position():
    """Section 5.3: EP of the engine's best move against EP of the played move, both from the search before the move."""
    def move(ply, best_wdl, played_wdl, before=None, after=None, same=False):
        san, uci = ("e4", "e2e4") if same else ("a3", "a2a3")
        best = line(1, "e2e4", "e4", ev(30, wdl=best_wdl))
        played = dict(uci=uci, san=san, eval=ev(10, wdl=played_wdl), pv=[uci], pvSan=[san])
        return row(ply, san, uci, ev(30, wdl=before), ev(10, wdl=after), candidates=[best], played=played)
    result = run(metrics.ExpectedPoints, ply=3, rows=(move(3, [300, 650, 50], [20, 800, 180]),))
    assert result.data["before"] == pytest.approx(.3 + .325) and result.data["after"] == pytest.approx(.02 + .4) and result.data["loss"] == pytest.approx(.205)
    black = run(metrics.ExpectedPoints, ply=2, rows=(move(2, [70, 900, 30], [70, 900, 30]),))
    assert black.data["before"] == pytest.approx(.03 + .45)  # Black's point of view
    # The engine's best move was played. The next search seeing less is no loss of this move.
    top = run(metrics.ExpectedPoints, ply=1, rows=(move(1, [70, 900, 30], [70, 900, 30], before=[70, 900, 30], after=[60, 900, 40], same=True),))
    assert top.data["loss"] == 0
    game = run(metrics.ExpectedPoints, rows=(move(1, [70, 900, 30], [70, 900, 30], same=True), move(2, [70, 900, 30], [80, 900, 20]), move(3, None, None)))
    assert game.status == "partial" and game.coverage["withWdl"] == 2
    assert metrics._points([500, 300, 300], "white") == pytest.approx((500 + 150) / 1100, abs=1e-4)  # normalised
    assert metrics._points([0, 0, 0], "white") is None and metrics._points([5, -1, 996], "white") is None
    none = run(metrics.ExpectedPoints, rows=tuple(move(n, None, None, before=[1, 998, 1], after=[1, 998, 1]) for n in (1, 2)))
    assert none.status == "unavailable" and none.reason == "NO_WDL"  # positions alone are not the comparison of 5.3


@pytest.mark.parametrize("tool, change", [(metrics.CriticalMoments, dict(limit=-1)), (metrics.CriticalMoments, dict(limit="many")),
                                          (metrics.CriticalMoments, dict(threshold=-5)), (metrics.CriticalMoments, dict(threshold="x"))])
def test_review_tools_refuse_out_of_range_settings(tool, change):
    with pytest.raises((ValueError, TypeError)):
        tool().validate({**tool.metadata.settings, **change})


def test_a_missed_mate_that_stays_winning_ranks_below_a_lost_game():
    rows = (row(1, "Qd1", "d8d1", ev(mate=3), ev(900), None, 2.5), row(2, "Kh8", "g8h8", ev(900), ev(900), 0, 0.0),
            row(3, "a3", "a2a3", ev(900), ev(900), 0, 0.0), row(4, "a6", "a7a6", ev(900), ev(900), 0, 0.0),
            row(5, "Bc4", "f1c4", ev(300), ev(-300), 600, 56.6))
    moments = run(metrics.CriticalMoments, rows=rows).data["moments"]
    assert [(m["ply"], m["mate"]) for m in moments] == [(5, None), (1, "lost-own-mate")]
