"""Parse and validate one completed standard game. python-chess decides every rule."""
from __future__ import annotations

import logging
from dataclasses import dataclass
import hashlib
import io
import re
import unicodedata

import chess
import chess.pgn

from ..errors import AppError
from ..settings import settings

logging.getLogger("chess.pgn").setLevel(logging.CRITICAL + 1)  # it would write parts of a refused game to the log

RESULTS = ("1-0", "0-1", "1/2-1/2")
STANDARD = ("", "standard", "chess", "from position", "normal")


@dataclass
class Parsed:
    pgn: str
    boards: list[chess.Board]      # P0..PN, each with its history, so repetition is known
    moves: list[chess.Move]
    clocks: list[int | None]
    headers: dict[str, str]
    result: str
    termination: str

    @property
    def initial_fen(self) -> str:
        return self.boards[0].fen()

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.pgn.encode()).hexdigest()


def clean(text: str | None, size: int = 120) -> str:
    """Names and headers come from strangers: no control or direction characters, bounded length."""
    return "".join(c for c in str(text or "") if unicodedata.category(c)[0] != "C").strip()[:size]


def refuse(code: str, message: str, **details) -> AppError:
    return AppError(code, 422, message, **details)


def parse(text: str) -> Parsed:
    limits = settings()
    if len(text.encode(errors="replace")) > limits.max_pgn_bytes:
        raise AppError("PGN_TOO_LARGE", 413, f"The PGN is larger than {limits.max_pgn_bytes // 1024} KiB", limitBytes=limits.max_pgn_bytes)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("﻿", "").replace("\0", "").strip()
    if not text:
        raise refuse("PGN_EMPTY", "The PGN is empty")
    stream = io.StringIO(text)
    try:
        game = chess.pgn.read_game(stream)
        following = chess.pgn.read_game(stream) if game else None
    except (ValueError, RecursionError) as error:
        raise refuse("PGN_INVALID", "The PGN cannot be read") from error
    if game is None:
        raise refuse("PGN_INVALID", "The PGN cannot be read")
    if following is not None:
        raise refuse("PGN_MULTIPLE_GAMES", "The text holds more than one game. Import them one at a time")
    if game.headers.get("Variant", "").strip().casefold() not in STANDARD:
        raise refuse("VARIANT_UNSUPPORTED", "Only standard chess is supported", variant=clean(game.headers["Variant"], 40))
    if game.errors:
        kind = game.errors[0]
        fen = isinstance(kind, ValueError) and "fen" in str(kind).casefold()
        raise refuse("PGN_INVALID_FEN" if fen else "PGN_ILLEGAL_MOVE", clean(str(kind), 200))
    board = game.board()
    if board.chess960 or not board.is_valid():
        raise refuse("PGN_INVALID_FEN", "The starting position is not a legal standard position")
    boards, moves, clocks = [board.copy()], [], []
    for node in game.mainline():
        if len(moves) >= limits.max_plies:
            raise refuse("PGN_TOO_LONG", f"The game is longer than {limits.max_plies} half-moves", limitPlies=limits.max_plies)
        if node.move not in board.legal_moves:
            raise refuse("PGN_ILLEGAL_MOVE", f"Illegal move at half-move {len(moves) + 1}", ply=len(moves) + 1)
        board.push(node.move)
        moves.append(node.move)
        boards.append(board.copy())
        clock = node.clock()
        clocks.append(None if clock is None else round(clock * 1000))
    if strays := unread(text, len(moves)):
        raise refuse("PGN_INVALID", f"Part of the move text cannot be read: {clean(strays, 40)}")
    headers = {clean(k, 40): clean(v, 300) for k, v in list(game.headers.items())[:60]}
    given, outcome = game.headers.get("Result", "*").strip(), board.outcome()
    tags, found = header_results(text), results(text)
    end = found[-1] if found else None
    written = {r for r in (*tags, *found) if r in (*RESULTS, "*")}
    if written == {"*"}:
        raise refuse("GAME_UNFINISHED", "Only completed games can be reviewed")
    if len(written) > 1:
        raise refuse("PGN_RESULT_CONFLICT", "The text gives different results", given=[clean(tag, 10) for tag in tags[:3]], moves=end)
    if found and mainline(text).split()[-len(found):] != found:
        raise refuse("PGN_INVALID", "The move text goes on after the result")
    if outcome and end in RESULTS and end != outcome.result():
        raise refuse("PGN_RESULT_CONFLICT", "The result does not match the final position", given=end, position=outcome.result())
    if outcome and given in RESULTS and given != outcome.result():
        raise refuse("PGN_RESULT_CONFLICT", "The result does not match the final position", given=given, position=outcome.result())
    result = given if given in RESULTS else outcome.result() if outcome else "*"
    if result == "*":
        raise refuse("GAME_UNFINISHED", "Only completed games can be reviewed")
    return Parsed(text, boards, moves, clocks, headers, result, termination(board, result, headers.get("Termination", "")))


def mainline(text: str) -> str:
    """The move text without headers, comments and variations."""
    body = re.sub(r"\{[^}]*\}|;[^\n]*|^%.*$|^\s*\[.*\]\s*$", " ", text, flags=re.M)
    while (shorter := re.sub(r"\([^()]*\)", " ", body)) != body:
        body = shorter
    return re.sub(r"(?<=\S)(1-0|0-1|1/2-1/2|\*)(?=\s|$)", r" \1", body)  # a result written onto the last move still counts


def header_results(text: str) -> list[str]:
    """Every Result tag of the header, which ends at the first line that is neither a tag nor a % escape line."""
    found = []
    for line in text.split("\n"):
        if not re.fullmatch(r"\s*(\[.*\])?\s*|%.*", line):
            break
        if tag := re.fullmatch(r'\s*\[Result\s+"([^"]*)"\]\s*', line):
            found.append(tag[1].strip())
    return found


def results(text: str) -> list[str]:
    """Every result in the move text, without comments and variations."""
    return [word for word in mainline(text).split() if word in (*RESULTS, "*")]


SAN = re.compile(r"([KQRBN][a-h]?[1-8]?x?[a-h][1-8]|([a-h]x)?[a-h][1-8](=?[QRBN])?|[O0]-[O0](-[O0])?)[+#]?")


def unread(text: str, plies: int) -> str:
    """The parser skips words it does not know. A game with such words may have lost moves, so it is refused."""
    body = mainline(text)
    words = re.sub(r"\$\d+|\d+\.+|\b(1-0|0-1|1/2-1/2)(?=\s|$)|\*|e\.p\.|[!?]+", " ", body).split()
    words = [w for w in words if w not in ("+", "#", "+-", "-+", "=", "+/-", "-/+", "…", "..", "...", ".")]
    strange = next((w for w in words if not SAN.fullmatch(w)), None)
    if strange or len(words) != plies:  # a known word count can still hide a move the parser read only in part
        return strange or (words[-1] if words else "?")
    return ""


def termination(board: chess.Board, result: str, note: str) -> str:
    """The board decides first. Otherwise the header text is mapped, and unknown stays unknown."""
    outcome = board.outcome()
    if outcome:
        return {chess.Termination.CHECKMATE: "checkmated", chess.Termination.STALEMATE: "stalemate",
                chess.Termination.INSUFFICIENT_MATERIAL: "insufficient", chess.Termination.SEVENTYFIVE_MOVES: "50move",
                chess.Termination.FIVEFOLD_REPETITION: "repetition"}.get(outcome.termination, "unknown")
    for pattern, name in ((r"resign", "resigned"), (r"timeout vs insufficient", "timevsinsufficient"), (r"time|forfeit", "timeout"), (r"abandon", "abandoned"),
                          (r"repetition", "repetition"), (r"agree", "agreed"), (r"50|fifty", "50move"), (r"insufficient", "insufficient")):
        if re.search(pattern, note, re.I):
            return name
    if result == "1/2-1/2":
        return "repetition" if board.is_repetition(3) else "50move" if board.is_fifty_moves() else "unknown"
    return "unknown"


def rows(game_id: str, parsed: Parsed) -> list[dict]:
    """Move rows with SAN, UCI and both positions, straight from the validated boards."""
    found = []
    for ply, (move, clock) in enumerate(zip(parsed.moves, parsed.clocks), 1):
        before, after = parsed.boards[ply - 1], parsed.boards[ply]
        found.append(dict(game_id=game_id, ply=ply, fullmove_no=before.fullmove_number, side="white" if before.turn else "black",
                          san=before.san(move), uci=move.uci(), before_fen=before.fen(), after_fen=after.fen(), clock_ms=clock))
    return found
