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
| `qwen3.5:4b` | 4.0 GB | first run 0/11 valid (squares written as words, ids of other positions); after the fixes below 8/11, then 7/11 with the stricter checks; 6–71 s per answer | **default** |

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

## Final run with `qwen3.5:4b`, in `sh scripts/verify-milestone 4` of 2026-12-14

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

## Known limits

- The checks are deterministic and cannot prove prose right. Interpretation, a figure attributed to the wrong side
  in free prose, or an unclear sentence can still pass. The page marks every answer as AI and keeps the verified line
  and records one click away.
- An answer takes 6 to 70 seconds on this Mac, more while other programs use the memory.
- A larger model may write better; it can be set with `CHESS_LAB_COACH_MODEL` and checked with
  `sh scripts/verify-milestone 4`.
