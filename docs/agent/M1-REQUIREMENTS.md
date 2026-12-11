# Milestone 1: requirements and evidence

Run everything with `sh scripts/verify-milestone 1`. Results of the last run are in `STATUS.md`.

| Requirement (section) | Evidence |
|---|---|
| Entry page, names, errors, recent players (2.2) | `apps/web/tests/workspace.test.tsx`, `tests/e2e/review.spec.ts` |
| Three panels, collapsed list, phone, themes, languages (2.3) | The same files. Pictures in `test-results/screens` after a run |
| History cards, older months, no duplicates (2.4) | `workspace.test.tsx`, `test_import.py` |
| Legal replay, clocks, flip, autoplay, copy, variations (2.5) | `board.test.tsx` replays nine golden games against python-chess |
| All states of the right panel (2.6) | `review.test.tsx` |
| Public data, 304, 404, 429, offline (4.1) | `test_import.py`, and `tests/live/smoke.py` with the real service |
| Storage, migration, backup, deletion (4.2) | `test_storage.py` |
| API contract, errors, events (4.3, 4.4) | `test_contract.py`, `contracts/` |
| Engine jobs, cache, cancel, timeout, restart (5.2) | `test_engine.py`, `smoke.py` |
| Scores, ten labels, phases, openings (5.3 to 5.5) | `test_scoring.py`, `test_classification.py`, `test_openings_phases.py`, `test_pipeline.py` |
| No invented rating (5.5) | `review.test.tsx`, `test_scoring.py` |
| Local only, hostile input, no stray requests (9.2) | `test_storage.py`, `test_contract.py`, the request check of every browser test |
| Licences (9.3) | `docs/licenses/THIRD_PARTY.md` |
| Speed and memory (9.1) | `docs/analysis/benchmark.md`, `tests/live/benchmark.py` |
| Fresh setup (9.4) | `scripts/setup` in a new clone, see `STATUS.md` |
