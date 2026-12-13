# Milestone 2: requirements and evidence

Run everything with `sh scripts/verify-milestone 2`. It includes every check of milestone 1. Results are in `STATUS.md`.

| Requirement (section) | Evidence |
|---|---|
| Month view, counts, unknown against empty, languages, Monday first (6.1) | `apps/web/tests/calendar.test.tsx`, `tests/e2e/review.spec.ts` |
| Quick periods, single days, custom ranges, headings per day (6.1) | `calendar.test.tsx` |
| Result, side, time class, review, opponent and order together (6.1) | `test_calendar.py` compares 810 combinations with a plain calculation |
| Totals only complete with full coverage (6.1) | `test_calendar.py`, `calendar.test.tsx` |
| Time zones, clock changes, leap day, year and month edges (6.1, 6.3) | `test_dates.py`, `test_calendar.py` |
| Only the needed UTC months, retries, 429, partial months (6.1, 6.3) | `test_calendar.py`, `tests/live/smoke.py` with the real service |
| Open game outside the filters, nothing cancelled (6.1) | `calendar.test.tsx`, `review.spec.ts` |
| Links, reload, filters per player (6.1) | `calendar.test.tsx`, `review.spec.ts` |
| Cursors, order, games that arrive meanwhile (6.1, 6.3) | `test_calendar.py` |
| Lichess players beside Chess.com players, completed standard games only (owner addition) | `test_lichess.py`, `workspace.test.tsx`, `tests/live/smoke.py` with the real Lichess |
| Migration keeps every stored row and link (4.2) | `test_storage.py`, also run on a copy of the owner's data |
| Keyboard, phone, both themes (6.2, 6.3) | `calendar.test.tsx`, `review.spec.ts`, pictures in `test-results/screens` |
