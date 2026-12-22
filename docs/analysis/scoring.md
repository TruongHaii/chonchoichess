# How a review is calculated

These are the app's own public rules. They are not the formulas of Chess.com or of any other product. Since `scoring_v2` the accuracy is fitted to Chess.com's published game accuracies, so it comes close to theirs, usually within a few points, but it is never the same number (see [accuracy-fit.md](accuracy-fit.md)). Each stored review records the versions below, so an old review keeps its meaning after a rule changes.

| Version | Covers |
|---|---|
| `pipeline_v5` | Which positions are searched, and how. v4 keeps Stockfish's WDL of every evaluation; v5 compares the played move with every candidate at one budget and checks a sacrifice over four plies |
| `scoring_v2`, `fitted_v1` | Winning chance, loss, accuracy. `scoring_v1` with `public_formula_v1` used the weighted and harmonic mean of the Lichess accuracy formula; `scripts/rescore` recalculates such reviews from their stored evaluations |
| `classifier_v1` | The ten move labels |
| `phase_v1` | Opening, middlegame, endgame |
| `lichess-openings@…` | The pinned opening data, see `licenses/THIRD_PARTY.md` |

## Searches

| Level | Target depth | Limit per search | Lines | Confirmation of `Great` and `Brilliant` |
|---|---|---|---|---|
| Quick | 13 | 2 s | 2 | Depth 17, 6 s |
| Standard | 18 | 10 s | 3 | Depth 22, 30 s |

A game with N half-moves has N + 1 evaluated positions. The move history goes to the engine, so it knows about repetitions. A position that the rules have ended is not searched. A resignation, a lost clock or an agreed draw ends the game but not the position, so the engine's evaluation stays.

A played move outside the listed lines is searched alone, as deep as the listed lines really came and with the same time limit. If it then scores higher than the best line, both moves are searched again together, 2 half-moves deeper and with twice the time, and that comparison counts. If the best and the played move were not searched equally deep, for example because the time ran out between two lines, both are searched again together at the depth that both can reach. A move whose best and played scores are not from one depth gets no centipawn loss, no winning-chance loss and no label, so it stays out of every average. The gap to the second move only counts when that move was searched as deep as the best one. If the comparison fails, the depths still differ, or a score is only an upper or lower bound, the move gets no label and the reason `UNSTABLE_SEARCH`. Reached depth, nodes and time are stored for each search. A search that stops at its time limit can give a slightly different result on another run.

## Numbers

Every evaluation is stored from White's side.

- Winning chance: `W = 100 / (1 + exp(-0.00368208 × cp))`, with cp limited to ±1000. A mate counts as 100 or 0, a drawn final position as 50.
- Loss for a label: W of the best move minus W of the played move, both from the same position and budget, never below 0.
- Centipawn loss: only when both are centipawn values. A move into or out of a forced mate has no centipawn loss and is marked with a reason instead. The average leaves such moves out.
- Accuracy of one move: the loss in an accuracy winning chance `A = 100 / (1 + exp(-0.0030656 × cp))` between the position before and the position after the move, read off a fitted curve with straight lines between its points: loss 0 → 100, 1 → 99.06, 2 → 96.46, 3.5 → 80.67, 5 → 58.85, 7.5 → 45.7, 10 → 17.62, 15 → 4.17, 20 or more → 0. Mates and final positions count as for W.
- Accuracy of one side: the power mean with exponent 0.4711 of its scored moves, `(mean of a^0.4711)^(1/0.4711)`, so one bad move costs more than in an average. Phases use the same calculation on their own moves.
- A missing value stays missing. It is shown as `—`, never as 0, and the summary is marked as provisional.

## Labels

The first rule that fits decides.

| Label | Rule |
|---|---|
| Best, forced | The only legal move |
| none | No usable evaluation, or an unstable search |
| Book | The position after the move is in the opening data, reached without leaving it before, and the loss is below 10 |
| Brilliant | Loss at most 2, really gives up at least 2 points of material, sound when taken, confirmed at the higher depth, still at least 48 %, and not already above 95 % |
| Great | The best move, at least 15 better than the second, confirmed, not a simple recapture, and the game was not won anyway |
| Best | The engine's first choice |
| Miss | After a mistake of the opponent: from at least 75 % down to at most 60 % |
| Blunder, Mistake, Inaccuracy | Loss of at least 20, 10 or 5 |
| Good, Excellent | Loss of at least 2, or less |

A missed mate that still leaves at least 75 % is an inaccuracy at most. `Brilliant` and `Great` moves of a finished review are saved automatically.

## Phases and opening

The endgame starts when pieces other than pawns and kings are worth at most 14 points together, or at most 20 without queens, and it never goes back. The opening lasts until the game leaves the opening data, but at least 8 and at most 20 half-moves. Transpositions are recognised by position. A game from its own starting position has no opening name.

## Estimated performance

There is no calibrated model yet, so the app shows `—` and says why. An accuracy is not a rating, and the app does not turn one into the other. The interface for a validated model exists in `app/analysis/performance.py`. The model itself is planned for milestone 3.
