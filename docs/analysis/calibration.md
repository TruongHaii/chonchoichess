# Estimated performance: calibration_v1

The review shows an estimated performance range only when a validated model file is configured. There is none by
default, and the card says `Chưa có mô hình Elo hiệu suất đã hiệu chỉnh`. Accuracy is never put into a rating formula.

## The workflow

1. **Examples.** One example per side of a completed, complete review: accuracy, centipawn loss (capped at 300),
   errors and blunders per own move, the number of own moves, the time class, the date and the rating label of that
   side. `python -m app.analysis.calibration --export examples.jsonl` writes them from the lab database, with the
   player name replaced by a hash. Any other source must be licensed for this use. The Lichess open database (CC0) is
   one such source. It must also be reviewed with the same engine settings as the games the model will judge.
2. **Rejection.** Games with fewer than 15 own moves or a missing measure are counted and left out.
3. **Split.** A fixed 30 % of players, chosen by a hash of the name, is held out. The test set is their games from the
   latest 30 % of dates. The fit uses only the other players' earlier games. No player and no later game reaches the fit.
4. **Baseline.** The median rating of the fitting set.
5. **Model.** Ridge regression on standardised features (penalty 1.0 per example; the intercept is not shrunk).
6. **Validation.** Mean absolute error on the test set, beside the baseline's. The model is kept only when it is
   better. The range shown is the prediction plus the 10 % and 90 % residuals of the test set, rounded outwards to 25.
7. **Model card.** `python -m app.analysis.calibration examples.jsonl card.json --name … --revision … --license …`
   writes the card either way: dataset name, revision, licence and SHA-256, preprocessing, features, split, rejected
   counts, baseline and model error, interval, feature ranges, rating range and time classes. It exits with 1 when
   the model is not validated.
8. **Use.** Set `CHESS_LAB_CALIBRATION=/path/card.json` and restart. A card that is not validated is not loaded.

## When no number is shown

| Reason | Meaning |
|---|---|
| `NO_CALIBRATED_MODEL` | No validated card is configured |
| `TOO_FEW_EXAMPLES` | Training needs at least 200 fitting and 50 test examples |
| `NOT_BETTER_THAN_BASELINE` | The model did not beat the median rating |
| `OUT_OF_DISTRIBUTION` | The game is too short, a measure is missing, its time class or a measure lies outside the fitting set |
| `PROVISIONAL_REVIEW` | The review does not cover every move |

The `performance-rating` tool asks the configured model at the time of the request, so a model added later also
answers for reviews stored before it. The summary of a review keeps the answer given when the review finished.

## State on 2026-12-13

The owner's database held 8 reviewed games, giving 14 rated examples. Training stops with `TOO_FEW_EXAMPLES`, so no
model is configured and the lab shows no number. The tests use synthetic examples made in the test file only to
check the method; no model from them is ever shipped.
