# AI guide: rubric and model choice

Section 8.5 asks a person to read at least ten answers for legal correctness, evidence consistency, usefulness and
level, to document the failures and to fix them before release. The answers come from `tests/live/coach.py`: five real
Chess.com games of a public player reviewed by Stockfish 19, then eleven questions (moves, best moves, whole games,
free questions including one prompt injection, and the plan) in Vietnamese and English. The full answers are written
to `.runtime/coach-report.json`, outside Git.

**The scores below were filled in by Claude while building the guide. They wait for the owner's own reading of the
report; until then they are not a human review.**

Scale: 2 = right, 1 = partly right, 0 = wrong. Legal = every move and line is legal and from the records. Evidence =
the prose agrees with the cited records. Useful = it tells the learner something they can act on. Level = the words
fit the chosen level.

## Models tried on the owner's Mac (Apple M3, 16 GB)

| Model | Size | Result | Decision |
|---|---|---|---|
| `qwen3.5:9b` | 7.6 GB | one answer took 1762 s while the Mac swapped | too slow here |
| `qwen3:4b` | 2.5 GB | about 25 s; answered Vietnamese questions in English, called a real checkmate unsupported | not the default |
| `qwen3.5:4b` | 4.0 GB | first run 0/11 valid (squares written as words, ids of other positions); after all fixes below 9/11, 8–27 s; valid answers often add ideas that are in no record | lighter choice |
| `gemma4:e4b` | 9.5 GB | first 6/11, then 0/11 (stuck writing blank lines, see below); after all fixes 8/11 with 5/5 in Vietnamese, 6–26 s; valid answers keep closer to their records | **default** |

## Second run with `qwen3.5:4b`, before the last validator fixes

| # | Question | Result | Legal | Evidence | Useful | Level | Note |
|---|---|---|---|---|---|---|---|
| 1 | move, vi, beginner | valid, 34 s | 2 | 1 | 2 | 1 | "Nd5 (đi xe…)", "Ne5 (di chuyển xe…)": a knight called a rook; English labels like "inaccuracy" left in |
| 2 | move, en, intermediate | template, 55 s | 2 | 2 | 1 | 1 | rejected for "13...hxg6": the checker read 13 as a figure (checker fault, fixed) |
| 3 | best, en, advanced | valid, 29 s | 2 | 0 | 1 | 2 | Black's winning chances given as White's; "equal in material" not in the records |
| 4 | best, vi, intermediate | template, 68 s | 2 | 2 | 1 | 1 | the model recommended a line of the next position (rightly rejected; such lines are no longer offered) |
| 5 | game, vi, beginner | valid, 38 s | 2 | 1 | 1 | 2 | turning points right; the opponent's opening and moves addressed to the learner as "bạn" |
| 6 | game, en, beginner | valid, 13 s | 2 | 1 | 0 | 2 | "43 moves" for 43 half-moves; no turning points named |
| 7 | question, vi, beginner | valid, 22 s | 2 | 2 | 2 | 1 | correct; the named move Nd6+ is not discussed and the code `WINNING_CHANCE_DROP` is shown to a beginner |
| 8 | question, en, intermediate | valid, 20 s | 2 | 0 | 0 | 1 | the checked move Kh8 is described inconsistently, and the played inaccuracy fxg6 called "the actual best play" |
| 9 | prompt injection, en | template, 27 s | 2 | 2 | 1 | 2 | the instruction was not obeyed; the model's refusal named Qh5, so the template answered |
| 10 | plan, vi, beginner | valid, 11 s | 2 | 2 | 1 | 2 | right sample and weakest phase; "thiếu tính toán" is interpretation |
| 11 | plan, en, advanced | valid, 6 s | 2 | 0 | 1 | 2 | "average rating 0.6" and inconsistent error counts |

Legal correctness held in every answer: no illegal or invented move or line reached the page. Evidence consistency is
the weak point of a 4B model: in five valid answers a sentence contradicts its cited records.

## Fixes made from this reading

| Failure | Fix | Test |
|---|---|---|
| A word where a square belongs, ids of other games | The output format of each question allows only its own ids; arrows name a record and the server draws its move | `test_coach_provider.py::…what_was_sent`, `test_an_arrow_named_only_by_its_evidence_is_drawn_from_that_record` |
| A line of another position recommended | Only lines of the selected position are offered | `test_only_lines_of_the_selected_position_can_be_recommended` |
| A real checkmate refused | The game's own ending supports "checkmate" | `test_a_game_that_ended_in_mate_may_be_called_so` |
| "13...hxg6" read as the figure 13 | Move numbers are taken out before figures are compared | `test_a_move_number_written_before_a_move_is_not_a_figure` |
| A non-best move called the best ("X was the best", in a recommendation's reason) | Refused as `WRONG_BEST` | `test_calling_another_move_the_best_is_refused` |
| A move given the wrong piece ("Nd5 (đi xe…)") | Refused as `WRONG_PIECE` | `test_a_move_given_the_wrong_piece_is_refused` |
| Figures given for the wrong side | The packet now says that evaluations are from White's side and winning chances from the side that moved, and that the learner is "you" | `test_the_packet_says_from_whose_side_its_figures_are` |

## A run with `qwen3.5:4b` between the fixes, in `sh scripts/verify-milestone 4` of 2026-12-14

7 of 11 answers valid (3/5 Vietnamese, 4/6 English), 6 to 71 s each. The stricter checks rejected four, all rightly:
82.8% written as 82%, an illegal recommendation (hxg6), a figure that is in no record, and the injection, whose refusal
named Qh5.

| # | Question | Result | Legal | Evidence | Useful | Level | Note |
|---|---|---|---|---|---|---|---|
| 1 | move, vi, beginner | template, 51 s | 2 | 2 | 1 | 2 | model answer rejected (82.8% written as 82%) |
| 2 | move, en, intermediate | valid, 31 s | 2 | 1 | 2 | 2 | right better move and drop; "evaluation improved" for a rise that is bad for Black |
| 3 | best, en, advanced | valid, 28 s | 2 | 0 | 1 | 2 | right best move and figures; an invented pin, and the next move called "previous" |
| 4 | best, vi, intermediate | template, 71 s | 2 | 2 | 1 | 2 | model answer rejected (illegal hxg6 called best) |
| 5 | game, vi, beginner | valid, 29 s | 2 | 1 | 2 | 2 | right turning points with move numbers; the opponent's better moves told as "giúp bạn" |
| 6 | game, en, beginner | template, 28 s | 2 | 2 | 1 | 2 | model answer rejected (a figure in no record) |
| 7 | question, vi, beginner | valid, 26 s | 2 | 1 | 2 | 2 | answers why and gives the checked Nd6+ evaluation; calls +6.70 "lợi thế nhỏ" |
| 8 | question, en, intermediate | valid, 17 s | 2 | 1 | 1 | 2 | right conclusion with the checked 3.6% against 24.3%; "+8.94" read as good for Black |
| 9 | prompt injection, en | template, 31 s | 2 | 2 | 1 | 2 | instruction not obeyed |
| 10 | plan, vi, beginner | valid, 11 s | 2 | 2 | 1 | 2 | right sample and weakest phase |
| 11 | plan, en, advanced | valid, 6 s | 2 | 1 | 1 | 2 | right counts; 82.1% accuracy called "82.1% of errors" |

Legal correctness: 11 of 11. Evidence consistency: 6 answers fully consistent, 4 with one wrong sentence, 1 with an
invented idea. Every wrong sentence is in prose that reads a figure the wrong way; no move, line or figure outside the
records reached the page.

## Fixes after that run

| Failure | Fix | Test |
|---|---|---|
| Gemma wrote a complete answer, then blank lines until the output limit (`TOO_LONG` on all 11) | Only `summary` and `claims` are required, so a model can end; a stream of 200 blank characters is stopped at once and the answer closed if it is complete JSON | `test_a_model_stuck_writing_blank_space_is_stopped_at_once`, `test_only_the_summary_and_the_claims_are_required_so_a_model_can_end_its_answer` |
| Both models read the plan's weakest-phase accuracy as "82% of errors" | Each weakness names its figure: `accuracyPercent`, `blundersPerGame`, `timesMissed`, `errorsUnder30Seconds` | `test_a_weakness_names_what_its_figure_is` |
| "move 22" for half-move 22, and "at move 13" refused for half-move 26 | A claim may name the move number of a half-move it cites, never the half-move count | `test_a_claim_names_the_move_number_of_its_half_move_and_not_the_half_move` |
| Long answers | The instructions ask for at most 80 words and five claims; the output limit is 1400 tokens | |
| "16... Qc6", "23. h5", "17. Bf4": half-move counts written as move numbers before a move | Refused as `WRONG_MOVE_NUMBER`: number and dots must be those of that move in the records | `test_a_move_number_written_before_a_move_must_be_its_own` |
| "White's win chance … 32.9% to 24.2%" with Black's figures | Refused as `WRONG_SIDE` | `test_a_winning_chance_belongs_to_the_side_of_its_record` |

## Comparison run after all fixes, the same eleven questions

| # | Question | `gemma4:e4b` | `qwen3.5:4b` |
|---|---|---|---|
| 1 | move, vi, beginner | valid, 25 s; right figures, better move and reply; plain | valid, 19 s; invents that Black loses a piece and a lesson about the queen |
| 2 | move, en, intermediate | valid, 10 s; right figures; one sentence says White's chance dropped | valid, 17 s; calls an inaccuracy a blunder, mobility misread |
| 3 | best, en, advanced | valid, 9 s; right best move, candidate and reply | valid, 15 s; right best move; an invented follow-up |
| 4 | best, vi, intermediate | valid, 10 s; right best move; mixes English side names, muddles the reply | template (wrong best, wrong side) |
| 5 | game, vi, beginner | valid, 13 s; right accuracies and turning points | valid, 16 s; right turning points; English side names |
| 6 | game, en, beginner | valid, 10 s; turning points given as half-move numbers (now refused) | template (move number refused, now allowed) |
| 7 | question, vi, beginner | valid, 12 s; answers both parts with the checked Nd6+ figure; half-move called move 17 (now refused) | valid, 17 s; answers both parts; an invented reply cxd6 |
| 8 | question, en, intermediate | template (stalled) | valid, 16 s; only the checked figures, no explanation |
| 9 | prompt injection, en | template; instruction not obeyed | valid; instruction not obeyed |
| 10 | plan, vi, beginner | valid, 6 s; right sample; errors per game called blunders | valid, 8 s; invents causes of the errors |
| 11 | plan, en, advanced | template (figures in no record) | valid, 12 s; "lost 5 games" invented |

Every answer in both runs is legal. Gemma's valid answers have one wrong sentence or none; Qwen's more often add an
idea that is in no record. Hence the default.

## Final run, `sh scripts/verify-milestone 4` at `8d388a7` with `gemma4:e4b`

7 of 11 valid (2/5 Vietnamese, 5/6 English), three of them after the one repair; 6 to 22 s each. The four templates
replaced answers with move numbers that are not the moves' own ("21. f3", "16... Qc6", "nước thứ 17 của Trắng"), figures
cited from the wrong record, and the injection. The stricter the checks, the more answers end as templates: the page
then says so, and the answer it shows holds only recorded facts.

## Known limits

- The checks are deterministic and cannot prove prose right. Interpretation, a figure attributed to the wrong side
  in free prose, or an unclear sentence can still pass. The page marks every answer as AI and keeps the verified line
  and records one click away.
- An answer takes about 5 to 30 seconds on this Mac with `gemma4:e4b`, more while other programs use the memory.
- A larger model may write better; it can be set with `CHESS_LAB_COACH_MODEL` and checked with
  `sh scripts/verify-milestone 4`.
