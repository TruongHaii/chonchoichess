import chess

from app.analysis import opening, performance, phase, sacrifice


def boards(*sans, fen=chess.STARTING_FEN):
    result = [chess.Board(fen)]
    for san in sans:
        board = result[-1].copy()
        board.push_san(san)
        result.append(board)
    return result


def test_names_the_deepest_known_position():
    found = opening.lookup(boards("e4", "e5", "Nf3", "Nc6", "Bb5", "a6"))
    assert found["eco"].startswith("C") and "Ruy Lopez" in found["name"] and found["deepestPly"] == 6 and found["exitPly"] is None


def test_transposition_reaches_the_same_name():
    a, b = opening.lookup(boards("d4", "d5", "c4", "e6", "Nc3")), opening.lookup(boards("c4", "e6", "Nc3", "d5", "d4"))
    assert a["deepestPly"] == b["deepestPly"] == 5
    assert (a["eco"], a["name"]) == (b["eco"], b["name"])


def test_unnamed_position_keeps_the_last_name_on_the_path():
    """1.d4 Nf6 2.c4 e6 is on known lines but has no name of its own, so the move order decides."""
    a, b = opening.lookup(boards("d4", "Nf6", "c4", "e6")), opening.lookup(boards("c4", "e6", "d4", "Nf6"))
    assert a["bookPlies"] == b["bookPlies"] == 4
    assert (a["deepestPly"], b["deepestPly"]) == (3, 2)


def test_book_does_not_resume():
    found = opening.lookup(boards("e4", "e5", "Ke2", "Ke7", "Ke1", "Ke8"))
    assert found["bookPlies"] < found["exitPly"] <= 4


def test_custom_start_has_no_opening():
    found = opening.lookup([chess.Board("8/8/8/4k3/8/4K3/4P3/8 b - - 0 1")])
    assert not found["available"] and found["name"] is None


def test_phases_are_monotonic_and_absent_ones_are_null():
    short = boards("e4", "e5", "Nf3", "Nc6")
    result = phase.phases(short, opening.lookup(short))
    assert result["labels"] == ["opening"] * 4 and result["boundaries"]["endgame"] is None
    ending = boards("Kd3", "Kd5", fen="8/8/8/4k3/8/4K3/4P3/8 w - - 0 1")
    assert phase.phases(ending, opening.lookup(ending))["labels"] == ["endgame", "endgame"]


def test_sacrifice_detection_ignores_even_trades():
    trade = chess.Board("r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 0 1")
    assert sacrifice.offers(trade, trade.parse_san("Bxc6")) == []
    greek = chess.Board("rnbq1rk1/pppnbppp/4p3/3pP3/3P4/2NB1N2/PPP2PPP/R1BQK2R w KQ - 0 1")
    move = greek.parse_san("Bxh7+")
    found = sacrifice.offers(greek, move)
    assert found and found[0][0].uci() == "g8h7" and found[0][1] == 2
    after = greek.copy()
    after.push(move)
    line = [chess.Move.from_uci(u) for u in ("g8h7", "f3g5", "h7g8", "d1h5")]
    assert sacrifice.verify(after, line, True, sacrifice.material(greek, True))["materialDelta"] == [-2, -2, -2, -2]
    # Section 5.4: compensation is checked over four to eight plies. A line that stops after two in a live position proves nothing.
    assert sacrifice.verify(after, line[:2], True, sacrifice.material(greek, True)) is None
    mate = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")  # a line that ends in mate early is complete
    assert sacrifice.verify(mate, [mate.parse_san("Rd8#")], True, sacrifice.material(mate, True) + 3) is not None


def test_performance_is_never_invented():
    assert performance.estimate({})["available"] is False
