import io

import chess.pgn
import pytest

from app.errors import AppError
from app.services import pgn
from tests.fixtures.golden import BLACK_FIRST, GOLDEN, PROMOTION, REFUSED, RESIGNED, game


@pytest.mark.parametrize("name", GOLDEN)
def test_golden_games(name):
    text, plies, last, placement, termination = GOLDEN[name]
    parsed = pgn.parse(text)
    rows = pgn.rows("g", parsed)
    assert (len(rows), rows[-1]["san"], rows[-1]["after_fen"].split()[0], parsed.termination) == (plies, last, placement, termination)
    reference = chess.pgn.read_game(io.StringIO(text))
    board = reference.board()
    for row, move in zip(rows, reference.mainline_moves(), strict=True):
        assert (row["before_fen"], row["san"], row["uci"]) == (board.fen(), board.san(move), move.uci())
        board.push(move)
        assert row["after_fen"] == board.fen()


@pytest.mark.parametrize("name", REFUSED)
def test_refused_text(name):
    text, code = REFUSED[name]
    with pytest.raises(AppError) as caught:
        pgn.parse(text)
    assert caught.value.code == code


def test_clocks_sides_and_numbers():
    assert [r["clock_ms"] for r in pgn.rows("g", pgn.parse(RESIGNED))] == [180000, 178500, 175000, None, None, None]
    black = pgn.rows("g", pgn.parse(BLACK_FIRST))
    assert [(r["side"], r["fullmove_no"]) for r in black] == [("black", 1), ("white", 2), ("black", 2)]
    assert [r["uci"] for r in pgn.rows("g", pgn.parse(PROMOTION))][1:4] == ["a1b2", "g7g8n", "a2a1q"]


def test_hostile_text_is_contained():
    parsed = pgn.parse(game("1. e4 {<script>alert(1)</script>} e5", "1-0").replace("Alpha", "<b>‮evil\x07</b>"))
    assert parsed.headers["White"] == "<b>evil</b>"  # shown as text by the website, never as markup
    with pytest.raises(AppError) as caught:
        pgn.parse("[A \"" + "x" * 300_000 + "\"]")
    assert (caught.value.code, caught.value.status) == ("PGN_TOO_LARGE", 413)


def test_annotations_are_not_mistaken_for_moves():
    parsed = pgn.parse(game("1. e4! $1 {good (really)} (1. d4 d5 (1... Nf6 2. c4)) 1... e5?! ; aside\n2. 0-0 Nc6", "1-0").replace("2. 0-0", "2. Nf3"))
    assert [m.uci() for m in parsed.moves] == ["e2e4", "e7e5", "g1f3", "b8c6"]


@pytest.mark.parametrize("header, end", [("1-0", "*"), ("1-0", "0-1"), ("*", "1-0"), ("1/2-1/2", "1-0")])
def test_header_and_move_text_have_to_agree(header, end):
    text = f'[Event "x"]\n[Result "{header}"]\n\n1. e4 e5 {{1-0 is only a comment}} (1... c5) 2. Nf3 {end}\n'
    with pytest.raises(AppError) as error:
        pgn.parse(text)
    assert error.value.code == "PGN_RESULT_CONFLICT"


@pytest.mark.parametrize("header, end", [('[Result "1-0"]', "1-0"), ('[Result "1-0"]', ""), ('[Event "x"]', "1-0")])
def test_one_result_is_enough(header, end):
    assert pgn.parse(f"{header}\n\n1. e4 e5 2. Nf3 {end}\n").result == "1-0"


@pytest.mark.parametrize("header, end, code", [("*", "*", "GAME_UNFINISHED"), ("*", "", "GAME_UNFINISHED"), (None, "*", "GAME_UNFINISHED"), ("*", "0-1", "PGN_RESULT_CONFLICT"), ("0-1", "*", "PGN_RESULT_CONFLICT")])
def test_a_game_marked_as_unfinished_is_refused_even_after_mate(header, end, code):
    head = f'[Result "{header}"]' if header else '[Event "x"]'
    with pytest.raises(AppError) as error:
        pgn.parse(f"{head}\n\n1. f3 e5 2. g4 Qh4# {end}\n")
    assert error.value.code == code


def test_a_mate_without_any_result_is_complete():
    assert pgn.parse('[Event "x"]\n\n1. f3 e5 2. g4 Qh4#\n').result == "0-1"


@pytest.mark.parametrize("moves, code", [("1. e4 0-1 1-0", "PGN_RESULT_CONFLICT"), ("1. e4 * 1-0", "PGN_RESULT_CONFLICT"), ("1. e4 1/2-1/2 e5 1-0", "PGN_RESULT_CONFLICT"), ("1. e4 1-0 e5 1-0", "PGN_INVALID"), ("1. e4 1-0 e5", "PGN_INVALID")])
def test_a_result_inside_the_moves_is_refused(moves, code):
    with pytest.raises(AppError) as error:
        pgn.parse(f'[Result "1-0"]\n\n{moves}\n')
    assert error.value.code == code


def test_results_in_comments_mean_nothing():
    assert pgn.parse('[Result "1-0"]\n\n1. e4 {0-1} (1. d4 {0-1}) e5 ; 1/2-1/2\n2. Nf3 1-0\n').result == "1-0"


@pytest.mark.parametrize("head", ['[Result "1-0"]\n[Result "0-1"]', '[Result "0-1"]\n[Result "1-0"]', '[Result "*"]\n[Result "1-0"]'])
def test_two_result_tags_have_to_agree(head):
    with pytest.raises(AppError) as error:
        pgn.parse(f"{head}\n\n1. e4 e5 2. Nf3\n")
    assert error.value.code in ("PGN_RESULT_CONFLICT", "GAME_UNFINISHED")


def test_a_tag_inside_a_comment_is_no_header():
    text = '[Result "1-0"]\n\n1. e4 {an old note:\n[Result "0-1"]\n} e5 2. Nf3 1-0\n'
    assert pgn.parse(text).result == "1-0"


def test_an_escape_line_does_not_end_the_header():
    with pytest.raises(AppError) as error:
        pgn.parse('% exported by a tool\n[Result "*"]\n[Result "1-0"]\n\n1. e4 e5 1-0\n')
    assert error.value.code in ("PGN_RESULT_CONFLICT", "GAME_UNFINISHED")


@pytest.mark.parametrize("move", ["e4z", "Nf3x", "e9", "Kxx"])
def test_every_move_word_has_to_be_a_move(move):
    with pytest.raises(AppError) as error:
        pgn.parse(f'[Result "1-0"]\n\n1. {move} 1-0\n')
    assert error.value.code == "PGN_INVALID"


@pytest.mark.parametrize("text", ['[Result "1-0"]\n\n1. e4*\n', '[Result "1-0"]\n\n1. f3 e5 2. g4 Qh4#*\n'])
def test_an_attached_unfinished_marker_still_counts(text):
    with pytest.raises(AppError) as error:
        pgn.parse(text)
    assert error.value.code in ("PGN_RESULT_CONFLICT", "GAME_UNFINISHED")
