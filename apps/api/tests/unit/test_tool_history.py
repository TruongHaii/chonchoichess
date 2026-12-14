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


def candidates(*cps):
    return [dict(rank=n, uci="", san="", eval=dict(kind="cp", whiteCp=cp, mateWhite=None, terminal=None)) for n, cp in enumerate(cps, 1)]


def test_time_on_important_positions_is_compared_with_the_rest():
    # White: move 1 only one good move (300 vs -300 cp), moves 3 and 5 quiet. Thinks: 10 s, 2 s, 4 s.
    rows = tuple(dict(ply=n, side="white" if n % 2 else "black", classification="best", lossWinPct=0.0,
                      candidates=candidates(300, -300) if n == 1 else candidates(20, 15)) for n in range(1, 7))
    result = clocked("60", [50_000, 59_000, 48_000, 58_000, 44_000, 57_000], review=dict(rows=rows))
    white = result.data["sides"]["white"]
    assert (white["importantMoves"], white["thinkImportant"], white["thinkOther"]) == (1, 10.0, 3.0) and white["shareImportant"] == round(10 / 16, 3)
    assert clocked("60", [50_000, 59_000]).data["sides"]["white"]["shareImportant"] is None  # no review: not known


def test_trends_filter_by_the_players_rating_and_count_stored_motifs():
    games = [dict(played(n), ratings=dict(white=1200 + 100 * n, black=1500)) for n in range(6)]
    games[0]["tactics"] = dict(events=[dict(side="white", kind="missed", verified=True, motifs=[dict(motif="fork"), dict(motif="fork")]),
                                       dict(side="white", kind="played", verified=True, motifs=[dict(motif="pin")]),
                                       dict(side="black", kind="played", verified=True, motifs=[dict(motif="skewer")]),
                                       dict(side="white", kind="played", verified=False, motifs=[dict(motif="skewer")])])
    result = trends(games, ratingFrom=1300, ratingTo=1600)
    assert result.coverage["games"] == 4  # 1300, 1400, 1500 and 1600
    every = trends(games)
    assert every.data["motifs"] == dict(games=1, played=dict(pin=1), missed=dict(fork=1))


def test_one_history_range_for_every_player_tool():
    from app.tools import history, style
    base = dict(timeClass="all", color="both", since=0, until=0, ratingFrom=0, ratingTo=0)
    game = lambda end, rating, color="white", tc="blitz": dict(endTime=end, color=color, timeClass=tc, ratings=dict(white=rating, black=1500))
    assert history.within(base, game(100, None))
    assert [history.within(base | dict(since=100, until=200), game(t, 1500)) for t in (99, 100, 199, 200)] == [False, True, True, False]
    assert [history.within(base | dict(ratingFrom=1400, ratingTo=1600), game(1, r)) for r in (1399, 1400, 1600, 1601, None)] == [False, True, True, False, False]
    assert not history.within(base | dict(ratingTo=1600), game(1, None))  # an unrated game is not known to be in any band
    assert not history.within(base | dict(color="black"), game(1, 1500)) and not history.within(base | dict(timeClass="rapid"), game(1, 1500))
    for tool in (history.PerformanceTrends(), history.TimeUse(), style.PlayingStyle()):
        settings = tool.metadata.settings
        assert {"since", "until", "ratingFrom", "ratingTo"} <= set(settings), tool.metadata.id
        tool.validate(settings)
        assert {"from", "to", "tz"} <= set(settings)
        for wrong in (dict(since=200, until=100), dict(ratingFrom=1600, ratingTo=1400), dict(ratingTo=5000), dict(since=-1), dict(since=1.5), dict(until=True),
                      {"from": "2026-02-30"}, {"from": "2026-3-1"}, {"from": 5}, {"from": "2026-03-02", "to": "2026-03-01"}, dict(tz="Mars/Olympus")):
            with pytest.raises(ValueError):
                tool.validate(settings | wrong)


def test_local_days_are_turned_into_moments_on_the_server():
    from app.tools import history
    base = dict(timeClass="all", color="both", since=0, until=0, ratingFrom=0, ratingTo=0, tz="Asia/Ho_Chi_Minh")
    low, high = history.edges(base | {"from": "2026-03-01", "to": "2026-03-01"})
    assert (low, high) == (1772298000, 1772384400)  # 2026-02-28 17:00 and 2026-03-01 17:00 UTC
    game = lambda end: dict(endTime=end, color="white", timeClass="blitz", ratings={})
    chosen = base | {"from": "2026-03-01", "to": "2026-03-01"}
    assert [history.within(chosen, game(t)) for t in (low - 1, low, high - 1, high)] == [False, True, True, False]
    assert history.edges(base | {"from": "2026-03-08", "to": "2026-03-08", "tz": "America/New_York"}) == (1772946000, 1773028800)  # a day of 23 hours
    assert history.edges(base | dict(since=1772300000) | {"from": "2026-03-01"})[0] == 1772300000  # the later start wins


def test_trends_never_mix_review_levels():
    """Quick, Standard and Deep reviews search differently, so their numbers are not averaged together."""
    games = [played(n) for n in range(4)] + [{**played(n), "preset": "quick", "summary": summary(40.0, 90.0)} for n in range(4, 6)]
    result = trends(games)
    assert result.coverage["games"] == 4 and result.coverage["excluded"] == 2 and "VERSIONS_EXCLUDED" in result.warnings
    assert result.data["accuracy"]["mean"] == 80.0 and result.data["versions"]["preset"] == "standard"
    assert {g["preset"] for g in result.data["games"]} == {"standard"}


@pytest.mark.parametrize("tool, change", [
    (history.PerformanceTrends, dict(last=-3)), (history.PerformanceTrends, dict(last="x")), (history.PerformanceTrends, dict(last=True)),
    (history.TimeManagement, dict(pressureShare=2)), (history.TimeManagement, dict(pressureSeconds=-1)), (history.TimeManagement, dict(important="a"))])
def test_out_of_range_settings_are_refused_before_a_run(tool, change):
    with pytest.raises((ValueError, TypeError)):
        tool().validate({**tool.metadata.settings, **change})
