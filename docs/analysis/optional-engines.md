# Optional engines and tables

Three tools of milestone 3 use programs or data that the lab does not install. Without them, the tools say
`unavailable` with a reason, and every other tool works. `scripts/doctor` lists what it finds.

| Tool | Needs | Reason codes when missing |
|---|---|---|
| `engine-comparison`: a second engine beside Stockfish | LCZero and one network | `NO_LC0`, `NO_LC0_NETWORK` |
| `human-difficulty`: how likely a player of a level finds a move | LCZero and the Maia networks | `NO_LC0`, `NO_MAIA`; per game `NO_RATING`, `OUT_OF_RANGE` |
| `tablebase`: the exact result of an endgame | Syzygy tables | `NO_TABLES`; per game `NOT_COVERED` |

Set the paths in the environment of `scripts/start`, for example in your shell profile, then restart the site.

## LCZero

```sh
brew install lc0          # 0.32.1 at the time of writing, GPL-3.0-or-later
export CHESS_LAB_LC0=/opt/homebrew/bin/lc0          # optional: found on PATH and in Homebrew
export CHESS_LAB_LC0_WEIGHTS=~/chess/lc0/network.pb.gz
```

Networks are listed at https://lczero.org/play/networks/bestnets/. Check the licence shown with the network you
choose. The tool reports the engine name, the network file and its SHA-256, and the node budget (`nodes`, default
800). For a whole game it searches the `limit` positions (default 20) where the review saw the largest drop.

## Maia

Maia networks are LCZero networks trained to predict human moves at one rating level, from the CSSLab project
(https://github.com/CSSLab/maia-chess, GPL-3.0). Put `maia-1100.pb.gz` to `maia-1900.pb.gz` in one folder:

```sh
export CHESS_LAB_MAIA=~/chess/maia
```

The tool uses the level nearest the mover's rating from the game, or the `rating` setting, and refuses ratings more
than 100 points outside the levels found. It searches one node with `VerboseMoveStats` and reads the network's
probability for each legal move. This is a prediction of human choices at that level, not a judgement of the move.

## Syzygy

Tables for up to five pieces take about 1 GB; three and four pieces need only a few megabytes. Both WDL (`.rtbw`) and
DTZ (`.rtbz`) files are needed. They are published at https://tablebase.lichess.ovh/tables/standard/.

```sh
export CHESS_LAB_SYZYGY=~/chess/syzygy/3-4-5        # several folders: separate them with ':'
```

Positions with castling rights or more pieces than the largest table are not covered. A win whose distance to a
capture or pawn move, added to the halfmove clock, passes 100 half-moves is shown as a draw under the 50-move rule.

## Tests

`apps/api/tests/integration/test_optional_adapters.py` checks the three tools against stand-ins that speak the same
formats (`tests/fixtures/fake_lc0.py` prints LCZero's UCI lines, including castling written as king takes rook). The
last three tests use the real installations and are skipped, by name, when they are missing.

Recorded on 2026-12-13 on the owner's Mac: LCZero, a network, Maia and Syzygy tables were not installed, so those three
tests were skipped.
