# Accuracy fitted to Chess.com

The owner asked on 2026-12-22 for the accuracy to land on Chess.com's numbers while the app still calculates it itself. Chess.com does not publish its formula (CAPS2) or the depth and settings of its server engine, so an identical number is not possible from outside. This page records what was fitted, on what data, and how close it comes.

## What Chess.com publishes

- Moves are labelled by the expected points they lose: Best 0, Excellent up to 0.02, Good up to 0.05, Inaccuracy up to 0.10, Mistake up to 0.20, Blunder above. `classifier_v1` already uses these limits (2, 5, 10 and 20 points of winning chance).
- Its expected points depend on the player's rating; no formula is given.
- Accuracy is CAPS2, compared with the top engine moves; no formula is given. The engine page says server analysis, Game Review included, uses Stockfish 18 with the full network; no depth is given.
- The public game archive (`api.chess.com/pub/player/{name}/games/{YYYY}/{MM}`) carries `accuracies` for a game once someone has run Game Review on it. Those are the reference numbers here.

## Data and method

- 2,381 public standard games with `accuracies`, from the owner's account, the 47 opponents of their last two months and two titled players; games before 2022 are left out because they still carry the scores of CAPS version 1.
- 408 of them were evaluated with Stockfish 19 at depth 14, one thread, every position: 280 with White under 1500, 120 above, and the owner's own reviewed games.
- Two thirds of the games other than the owner's fit the constants by minimising the mean absolute error of both sides' accuracy. The other third, and the owner's games, only test.
- Tried and not kept: the Lichess formula refitted (3.6 points), the same with book moves left out (3.9) and with a winning chance that depends on the rating (3.8). A free curve over the loss with a power mean did best.

## Result

Mean absolute error against Chess.com's accuracy, per side, on games the fit never saw:

| Games | `public_formula_v1` | `fitted_v1` | Within 5 points |
|---|---|---|---|
| Test games (260 sides) | 8.0 | 2.8 | 84 % |
| White under 1500 (174) | 10.1 | 3.2 | 79 % |
| Owner's games since 2022 (22) | 11.5 | 2.6 | 91 % |

Single games can still be 5 to 9 points off, most of all short ones. The app's reviews use depth 13 or 18 with several lines, so their numbers can differ slightly from the depth 14 used for the fit.

## Rules

See `scoring_v2` in [scoring.md](scoring.md). `scripts/rescore` gives reviews of an older scoring version the new accuracy from their stored evaluations, as new reviews beside the old ones, after a backup.
