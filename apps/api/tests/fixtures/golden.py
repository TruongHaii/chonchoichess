"""Golden games. Expected values were written by hand from the rules, then checked against python-chess."""

def game(moves: str, result: str, **headers) -> str:
    head = dict(Event="Fixture", Site="Local", Date="2026.01.02", Round="1", White="Alpha", Black="Beta", Result=result, **headers)
    return "\n".join(f'[{k} "{v}"]' for k, v in head.items()) + f"\n\n{moves} {result}\n"


MATE = game("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7#", "1-0", Termination="Alpha won by checkmate")
RESIGNED = game("1. e4 {[%clk 0:03:00]} 1... e5 {[%clk 0:02:58.5]} 2. Nf3 {[%clk 0:02:55]} 2... Nc6 3. Bb5 a6", "0-1", Termination="Beta won by resignation")
TIMEOUT = game("1. d4 d5 2. c4 e6", "1-0", Termination="Alpha won on time")
CASTLING = game("1. e4 e5 2. Nf3 d6 3. Bc4 Be6 4. O-O Nc6 5. d3 Qd7 6. Nc3 O-O-O", "1/2-1/2", Termination="Game drawn by agreement")
EN_PASSANT = game("1. e4 a6 2. e5 d5 3. exd6 cxd6", "1/2-1/2")
PROMOTION = game("1. Kd2 Kb2 2. g8=N a1=Q 3. Nf6", "1/2-1/2", SetUp="1", FEN="8/6P1/8/8/8/8/p7/k3K3 w - - 0 1")
REPETITION = game("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 4. Ng1 Ng8", "1/2-1/2", Termination="Game drawn by repetition")
STALEMATE = game("1. e3 a5 2. Qh5 Ra6 3. Qxa5 h5 4. h4 Rah6 5. Qxc7 f6 6. Qxd7+ Kf7 7. Qxb7 Qd3 8. Qxb8 Qh7 9. Qxc8 Kg6 10. Qe6", "1/2-1/2")
BLACK_FIRST = game("1... Kd7 2. Kd2 Kd6", "1/2-1/2", SetUp="1", FEN="4k3/8/8/8/8/8/4P3/4K3 b - - 0 1")

GOLDEN = {
    # name: (pgn, plies, last SAN, final placement, termination)
    "mate": (MATE, 7, "Qxf7#", "r1bqkb1r/pppp1Qpp/2n2n2/4p3/2B1P3/8/PPPP1PPP/RNB1K1NR", "checkmated"),
    "resigned": (RESIGNED, 6, "a6", "r1bqkbnr/1ppp1ppp/p1n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R", "resigned"),
    "timeout": (TIMEOUT, 4, "e6", "rnbqkbnr/ppp2ppp/4p3/3p4/2PP4/8/PP2PPPP/RNBQKBNR", "timeout"),
    "castling": (CASTLING, 12, "O-O-O", "2kr1bnr/pppq1ppp/2npb3/4p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1", "agreed"),
    "en passant": (EN_PASSANT, 6, "cxd6", "rnbqkbnr/1p2pppp/p2p4/8/8/8/PPPP1PPP/RNBQKBNR", "unknown"),
    "promotion": (PROMOTION, 5, "Nf6", "8/8/5N2/8/8/8/1k1K4/q7", "unknown"),
    "repetition": (REPETITION, 8, "Ng8", "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR", "repetition"),
    "stalemate": (STALEMATE, 19, "Qe6", "5bnr/4p1pq/4Qpkr/7p/7P/4P3/PPPP1PP1/RNB1KBNR", "stalemate"),
    "black first": (BLACK_FIRST, 3, "Kd6", "8/8/3k4/8/8/8/3KP3/8", "unknown"),
}

REFUSED = {
    # name: (pgn, error code)
    "empty": ("  \n", "PGN_EMPTY"),
    "text": ("hello there", "PGN_INVALID"),
    "illegal move": (game("1. e4 e5 2. Ke3", "1-0"), "PGN_ILLEGAL_MOVE"),
    "ambiguous move": (game("1. Nf3 d5 2. d4 e6 3. Nd2 e5", "1-0"), "PGN_ILLEGAL_MOVE"),
    "unknown word": (game("1. e4 e5 2. zz9 Nf3 Nc6", "1-0"), "PGN_INVALID"),
    "unfinished": (game("1. e4 e5", "*"), "GAME_UNFINISHED"),
    "two games": (MATE + "\n" + TIMEOUT, "PGN_MULTIPLE_GAMES"),
    "variant": (game("1. e4 e5", "1-0", Variant="Chess960"), "VARIANT_UNSUPPORTED"),
    "broken position": (game("1. e4", "1-0", SetUp="1", FEN="not a fen"), "PGN_INVALID_FEN"),
    "no king": (game("1. e4", "1-0", SetUp="1", FEN="8/8/8/8/8/8/4P3/4K3 w - - 0 1"), "PGN_INVALID_FEN"),
    "wrong result": (MATE.replace("1-0", "0-1"), "PGN_RESULT_CONFLICT"),
    "too long": (game(" ".join(f"{n}. {'Nf3 Nf6' if n % 2 else 'Ng1 Ng8'}" for n in range(1, 400)), "1/2-1/2"), "PGN_TOO_LONG"),
}
