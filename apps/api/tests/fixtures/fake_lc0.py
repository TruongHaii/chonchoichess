"""A stand-in for LCZero that speaks UCI as lc0 0.32 does, including VerboseMoveStats lines and castling written as king takes rook.

The policy is fixed so tests can check it: captures 4 parts, checks 2, other moves 1. The network name goes into the engine name.
"""
import sys

import chess

weights = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--weights=")), "none")
board, verbose = chess.Board(), False


def say(text):
    print(text, flush=True)


def lc0_uci(move):
    if board.is_castling(move):
        rook = chess.H1 if chess.square_file(move.to_square) == 6 else chess.A1
        return chess.Move(move.from_square, rook if board.turn else chess.square_mirror(rook)).uci()
    return move.uci()


for line in sys.stdin:
    words = line.split()
    if not words:
        continue
    if words[0] == "uci":
        say(f"id name Lc0 v0.32.1 fake {weights.rsplit('/', 1)[-1]}")
        say("option name VerboseMoveStats type check default false")
        say("uciok")
    elif words[0] == "isready":
        say("readyok")
    elif words[0] == "setoption" and "VerboseMoveStats" in words:
        verbose = words[-1] == "true"
    elif words[0] == "position":
        board = chess.Board() if words[1] == "startpos" else chess.Board(" ".join(words[2:8]))
        if "moves" in words:
            for uci in words[words.index("moves") + 1:]:
                board.push_uci(uci)
    elif words[0] == "go":
        moves = list(board.legal_moves)
        weight = {m: 4 if board.is_capture(m) else 2 if board.gives_check(m) else 1 for m in moves}
        total = sum(weight.values())
        if verbose:
            for move in moves:
                say(f"info string {lc0_uci(move):<5} ({move.from_square * 64 + move.to_square:<4}) N:       0 (+ 0) (P: {100 * weight[move] / total:5.2f}%) (WL:  -.-----) (Q:  0.00000)")
            say(f"info string node  ( 20) N:       1 (+ 0) (P: 100.00%) (WL:  0.01000) (Q:  0.01000)")
        best = max(moves, key=lambda m: (weight[m], m.uci()))
        say(f"info depth 1 seldepth 2 time 3 nodes 1 score cp 37 wdl 400 450 150 pv {best.uci()}")
        say(f"bestmove {best.uci()}")
    elif words[0] == "quit":
        break
