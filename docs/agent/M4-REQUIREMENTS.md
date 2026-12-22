# Milestone 4: requirements and evidence

Run everything with `sh scripts/verify-milestone 4`. It includes every check of milestones 1 to 3 and the live guide
check: real Chess.com games reviewed by the real Stockfish, then eleven questions to the real local model in
Vietnamese and English, the plan, practice and a restart. Results are in `STATUS.md`, the human rubric in
`docs/analysis/coach-rubric.md`.

| Requirement (section) | Evidence |
|---|---|
| AI Guide tab with the selected game and move, Vietnamese and English, three levels starting from the rating (8.1) | `coach.test.tsx`, browser test "the AI guide explains…" |
| Explain this move, explain the best move, review the whole game, questions in context (8.1) | `test_coach_provider.py`, `test_coach_validate.py`, `tests/live/coach.py` |
| A move named in a question is searched by Stockfish before any claim, or labelled not checked (8.1) | `test_coach_provider.py::test_a_move_named_in_a_question_is_checked_by_the_engine_before_any_claim`, `…_is_marked_unchecked_without_an_engine` |
| Practice from verified missed chances: answer hidden, hints, reveal, equally good moves accepted after a check, results saved (8.1, 8.5) | `test_training.py`, `coach.test.tsx` |
| Seven-day plan with its sample, weaknesses only from five reviewed games, no rating promise (8.1, 8.5) | `test_training.py`, `coach.test.tsx`, `tests/live/coach.py` |
| Answers and practice stored locally, exported and deleted; provider and model shown (8.1) | `test_coach_provider.py::test_history_persists_and_can_be_cleared_and_exported`, `coach.test.tsx`, Resources page |
| A real local model, a template fallback that says so, budgets, cancel, timeout, local endpoint only (8.2) | `test_coach_provider.py` (stand-in server), `tests/live/coach.py` (real model), ADR 0006 |
| Evidence packet from the selected game, review and move only; data is not instruction; no other player or review (8.3) | `test_coach_context.py`, `test_coach_validate.py::test_an_answer_that_obeys_an_instruction_planted_in_the_data_is_rejected` |
| Schema, evidence ids, legal lines, numbers, side, result, mate, arrows, unsafe content, language; one repair then template (8.4) | `test_coach_validate.py` (16 injected faults), `test_coach_provider.py` (repair and fallback) |
| Illegal move, incorrect score, fabricated id, wrong side, unsupported mate, injection and cross-game reference are refused (8.5) | `test_coach_validate.py::test_an_injected_fault_is_caught` |
| Human rubric of at least ten answers (8.5) | `docs/analysis/coach-rubric.md` |
| Every recommendation replays on the right board; no stale answer shown as current; history persists and clears (8.5) | `coach.test.tsx`, browser test |
| Name → game → review → date filter → tool → guide → practice → restart keeps the data; all earlier tests pass (8.5) | `sh scripts/verify-milestone 4`, `tests/live/coach.py` (restart), section 11 walkthrough in `STATUS.md` |
| No secret in the page, exports or logs (8.5) | `test_coach_provider.py` (logs), export has no setting or address |
