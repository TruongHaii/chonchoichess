# Playing style: style_v1

`playing-style` describes how a player tends to play. It counts what happened on the board over many games. It is
not a personality test, not a rating and not advice. Every measure carries its sample size and a 95 % interval.

## Measures

From every stored game of the player (reviewed or not), the latest 300 by default, at least 10 own moves each:

| Measure | Definition |
|---|---|
| `checks`, `captures`, `pawns` | Checks given, captures and pawn moves per 100 own moves; mean over games |
| `flank` | Own pawn moves on the a, b, g and h files between moves 6 and 30, per game |
| `enPrise` | Share of games with a move (after move 5) after which the opponent can win at least two points of material. This counts sacrifices **and** oversights: the moves alone cannot tell them apart |
| `castled`, `castleMove`, `long`, `opposite` | Share of games castled, the move number, share of long castling, share with the opponent castled on the other side |
| `queensEarly` | Share of games where both queens were off the board by move 20 |
| `endgame` | Share of games that reached an endgame (`phase_v1`) |
| `length` | Own moves per game |
| `openings` | Number of opening families (first part of the CC0 opening name) and the five most played |

From reviewed games only (complete reviews): mean accuracy with its interval, the spread of accuracy between games
(standard deviation) and blunders per game.

Means use a normal 95 % interval (none below five values). Shares use the Wilson 95 % interval.

## Minimum samples

Move measures need `minGames` games (default 20, at least 5); quality measures need `minReviewed` reviewed games
(default 10, at least 3). Below both, the tool answers `unavailable` with `TOO_FEW_GAMES` and the counts. With only
one part, it answers `partial` and lists the missing part.

## Filters

`timeClass` (all, bullet, blitz, rapid, daily), `color` (both, white, black), `last` (10 to 5000 games).

The stored result is reused until the player's set of games or reviews changes.
