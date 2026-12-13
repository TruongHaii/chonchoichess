"""Clock and trend tools on games whose numbers can be checked by hand."""
import pytest

from app.tools import history
from app.tools.base import Context, Request
from tests.unit.test_tool_metrics import ROWS


def clocked(control, clocks, review=None, **settings):
    moves = tuple(dict(ply=n, side="white" if n % 2 else "black", san=f"m{n}", uci="", clockMs=c) for n, c in enumerate(clocks, 1))
    tool = history.TimeManagement()
    return tool.run(Request(game_id="g"), Context(game=dict(timeControl=control), moves=moves, review=review, results={},
                                                  settings={**tool.metadata.settings, **settings}))


def test_time_controls_are_read_or_refused():
    assert history.control("180+2") == dict(kind="clock", base=180, increment=2)
    assert history.control("600") == dict(kind="clock", base=600, increment=0)
    assert history.control("1/86400") == dict(kind="correspondence", seconds=86400)
    assert history.control("-") is None and history.control(None) is None


def test_think_time_uses_the_increment():
    # 3+2: White 180 -> 175 (thought 7 s), Black 180 -> 181 (thought 1 s), White 175 -> 160 (17 s)
    result = clocked("180+2", [175_000, 181_000, 160_000, 5_000])
    thinks = [(m["ply"], m["think"]) for m in result.data["moves"]]
    assert thinks == [(1, 7.0), (2, 1.0), (3, 17.0), (4, 178.0)]
    assert result.data["sides"]["white"]["used"] == 24.0 and result.data["pressureBelow"] == 18.0
    assert result.status == "completed" and "NO_REVIEW_FOR_ERRORS" in result.warnings


def test_missing_clocks_and_controls_are_said():
    assert clocked("180", [None, None]).reason == "NO_CLOCKS"
    assert clocked("1/86400", [1, 2]).reason == "CORRESPONDENCE"
    assert clocked(None, [1, 2]).reason == "NO_TIME_CONTROL"
    partial = clocked("60", [50_000, None, 30_000])
    assert partial.status == "partial" and partial.coverage == dict(moves=3, withClock=2)


def test_errors_under_pressure_come_from_the_review():
    review = dict(rows=tuple({**r, "classification": c} for r, c in zip(ROWS, ("best", "inaccuracy", "blunder", "best", "best"))))
    result = clocked("60", [50_000, 55_000, 5_000, 40_000, 2_000], review=review)  # White moves 3 and 5 start below 10 s? Only 5 does
    white = result.data["sides"]["white"]
    assert [m["pressure"] for m in result.data["moves"] if m["side"] == "white"] == [False, False, True]
    assert white["errorRatePressure"] == 0.0 and white["errorRateCalm"] == 0.5


def summary(accuracy, acpl, counts=None, opening="Italian Game: Two Knights"):
    side = dict(accuracy=accuracy, acpl=acpl, moves=30, counts=counts or dict(blunder=1, mistake=0, inaccuracy=2, miss=0),
                phases=dict(opening=90.0, middlegame=accuracy, endgame=None))
    return dict(white=side, black=side, opening=dict(eco="C55", name=opening), provisional=False)


def played(n, outcome="win", accuracy=80.0, time_class="blitz", versions=None, opening="Italian Game: Two Knights"):
    return dict(gameId=f"g{n}", color="white", outcome=outcome, endTime=1000 - n, timeClass=time_class, plies=60, timeControl="180", rated=True, ratings={},
                reviewId=f"r{n}", preset="standard", versions=versions or dict(scoring="scoring_v1", accuracy="public_formula_v1", classifier="classifier_v1"),
                summary=summary(accuracy, 30.0, opening=opening))


def trends(games, facts=None, **settings):
    tool = history.PerformanceTrends()
    return tool.run(Request(player="p"), Context(game=None, moves=(), review=None, results={}, settings={**tool.metadata.settings, **settings},
                                                 history=tuple(games), facts=facts or {}))


def test_trends_keep_one_set_of_versions_and_show_the_selection():
    games = [played(n, accuracy=70.0 + n) for n in range(6)] + [played(9, versions=dict(scoring="scoring_v0"))]
    result = trends(games, facts=dict(games=40, outcomes=dict(win=20, draw=5, loss=15)))
    assert result.coverage == dict(games=6, excluded=1, stored=40) and set(result.warnings) == {"ANALYZED_GAMES_ONLY", "VERSIONS_EXCLUDED"}
    assert result.data["accuracy"]["mean"] == 72.5 and result.data["accuracy"]["n"] == 6 and result.data["accuracy"]["low"] < 72.5 < result.data["accuracy"]["high"]
    assert result.data["errorsPerGame"]["mean"] == 3.0 and result.data["openings"][0] == dict(family="Italian Game", games=6, score=1.0, accuracy=72.5)
    assert result.data["selection"] == dict(reviewed=dict(win=6, draw=0, loss=0), all=dict(win=20, draw=5, loss=15), stored=40)


def test_trends_filter_and_say_when_nothing_is_left():
    games = [played(1, time_class="rapid"), played(2), played(3)]
    assert trends(games, timeClass="rapid").coverage["games"] == 1
    assert trends(games, last=2).coverage["games"] == 2
    assert trends(games, timeClass="bullet").reason == "NO_REVIEWED_GAMES"
    assert history.interval([1.0, 2.0]) == dict(mean=1.5, low=None, high=None, n=2)
