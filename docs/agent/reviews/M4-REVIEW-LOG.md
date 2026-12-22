# Milestone 4 review log

## Official round on `739421c`, 2026-12-14

`./lab verify 4` passed (`sh scripts/verify-milestone 4` with the real `gemma4:e4b`, and `./lab test`: 163, 2 skipped).
Evidence: `b37a230` on `m4/integration`. Both reviews failed. Held for the owner, not repaired, as the owner asked:

| Point | By | State |
|---|---|---|
| `Answer.tsx:24, 49`, `validate.py:100, 223`: a whole-game answer can recommend a turning point's line, but has no top-level half-move, so its Replay button never shows (section 8.5) | Claude and Codex | Held |
| `service.py:179-180`: the export holds the solutions of unsolved practice positions, a way around the reveal gate (section 8.5) | Codex | Held |
| `CoachTab.tsx:44-62`: after clearing the history, answers given during the visit stay on screen until the tab remounts | Codex | Held |
| `CoachTab.tsx:39, 52-54`, `service.py:152-159`: history is fetched by game only, so two players who imported the same game can see each other's questions | Codex | Held |
| `validate.py:240-253`: move numbers are derived from the half-move index, so a PGN starting from a position with Black to move on move 25 has a correct `25...Nf6` refused | Codex | Held |
| `tests/live/coach.py`: `CHESS_LAB_COACH_REPORT` accepts any path, so an inherited value could write questions and answers outside the project | Codex | Held |

### Repair, 2026-12-14

Fixed at the owner's word, each with a test that failed first (the report path by trying three paths outside it):

| Point | Fix |
|---|---|
| Whole-game recommendations could not be replayed | Each recommendation stores the half-move it replaces, and the page replays it from there; "show on board" marks the move of the first annotated record |
| The export held the answers of unsolved positions | The export holds solutions only of positions solved or revealed, as the page does |
| Answers of the visit stayed after clearing | Clearing also forgets the answers given during the visit |
| History of one game shared between players | History and clearing are per player: a player's page reads only that player's answers, the study page only those asked without a player |
| Move numbers derived from the half-move count | Move numbers come from the position of each record (its FEN), so games from a set-up position are checked right |
| The live report path was unrestricted | `CHESS_LAB_COACH_REPORT` must name a `.json` file inside the project's ignored `.runtime` folder |

## Owner walkthrough, section 11, on a copy of the live database

On 2026-12-14 with the code of `739421c`, on a copy of `.runtime/chess-lab.sqlite` (migration 0002): upgraded to 0004
with a copy kept, 3 reviewed games of the owner and the calendar opened, 20 tools listed, the guide answered a move with
`gemma4:e4b` (valid, 41 s), plan (3 reviewed of 44 stored, sample limited), 15 practice positions with answers hidden,
an attempt judged by Stockfish, then a restart kept the review, the answer and the attempt, with no engine left
running. Not walked: a fresh install on another Mac.
