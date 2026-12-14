# Development status

Updated 2026-12-14.

| Item | State |
|---|---|
| Milestone 0 | Built. The last official round (27) passed its checks; Codex failed the review with one point, held for the owner (`reviews/M0-REVIEW-LOG.md`). Not approved |
| Milestone 1 | Built and checked on `m1/integration`. The last official round (8) passed its checks; Codex failed the review with six points, held for the owner (`reviews/M1-REVIEW-LOG.md`). Not approved |
| Milestone 2 | Built and checked on `m2/integration`: calendar, periods, filters, time class beside the refresh button, Lichess. The official round on 2026-12-14 passed its checks; Claude and Codex failed the review, five points held for the owner (`reviews/M2-REVIEW-LOG.md`). Not approved |
| Milestone 3 | Built on `m3/integration`, started on the owner's word of 2026-12-13. Evidence in `M3-REQUIREMENTS.md`. The official round on 2026-12-14 passed its checks; Claude and Codex failed the review, twelve points held for the owner (`reviews/M3-REVIEW-LOG.md`). Not approved |
| Milestone 4 | Built on `m4/integration`, started on the owner's word of 2026-12-13 with a local model through Ollama. Evidence in `M4-REQUIREMENTS.md`, rubric in `docs/analysis/coach-rubric.md` (filled in by Claude, waits for the owner's reading). The official round on 2026-12-14 passed its checks; Claude and Codex failed the review, six points held for the owner (`reviews/M4-REVIEW-LOG.md`, also the section 11 walkthrough on a copy of the live data). Not approved |
| Contract version | v1, `contracts/openapi.json` |

## Last checks of milestone 4

`sh scripts/verify-milestone 4` at `8d388a7`, which includes every check of milestones 1 to 3, on 2026-12-14, exit 0:

| Check | Result |
|---|---|
| API, engine, scoring, storage, calendar, Lichess, tools, guide, practice | 423 passed, 3 skipped (real LCZero, Maia and Syzygy: not installed) |
| Website | 149 passed |
| Browser, with the real Stockfish (the guide in template mode) | 13 passed |
| Real Chess.com, Lichess and Stockfish | 19 passed |
| Every P0 tool on a real game reviewed by the real Stockfish | 36 passed |
| The guide with the real local model `gemma4:e4b` (Ollama 0.40.21), 11 questions in Vietnamese and English, plan, practice, restart | 24 passed; 7 of 11 model answers valid (3 after one repair), 4 replaced by the template; 6 to 22 s per answer |

The browser tests run the guide with its templates, so they repeat; the real model is checked by `tests/live/coach.py`.

## Last checks of milestone 3

`sh scripts/verify-milestone 3`, which includes every check of milestones 1 and 2 and their fixes from the official round, on 2026-12-13, exit 0:

| Check | Result |
|---|---|
| API, engine, scoring, storage, calendar, Lichess, tools | 334 passed, 3 skipped (real LCZero, Maia and Syzygy: not installed) |
| Website | 137 passed |
| Browser, with the real Stockfish | 12 passed |
| Real Chess.com, Lichess and Stockfish | 19 passed |
| Every P0 tool on a real game reviewed by the real Stockfish | 36 passed |

## Last checks of milestone 2

`sh scripts/verify-milestone 2`, which includes every check of milestone 1, on 2026-12-13:

| Check | Result |
|---|---|
| API, engine, scoring, storage, calendar, Lichess | 261 passed |
| Website | 119 passed |
| Browser, with the real Stockfish | 11 passed |
| Real Chess.com, Lichess and Stockfish | 19 passed |

The migration to `0002` was also run on a copy of the owner's data: all eight tables identical, no broken link.

## Last checks of milestone 1

`sh scripts/verify-milestone 1` in a new clone, after `sh scripts/setup`, and again in the sandbox of the gate:

| Check | Result |
|---|---|
| API, engine, scoring, storage | 200 passed, 0 skipped |
| Website | 98 passed |
| Browser, with the real Stockfish | 8 passed |
| Real Chess.com and Stockfish, restart and killed app | 15 passed |
| Coordinator (`./lab test`) | 150 run, 148 passed, 2 opt-in launchd tests skipped |

Versions: macOS 26.6.2 on Apple M3, Python 3.14.6, Node.js 25.0.0, Stockfish 19. Times and memory are in `docs/analysis/benchmark.md`.

## Not verified

- The AI guide's prose. The checks prove every move, line, evidence id and figure, not the explanation around them;
  the rubric found sentences that read a figure the wrong way. A person has not yet read the answers.
- Other local models than those in `docs/analysis/coach-rubric.md`, and remote providers, which the guide does not have.

- Intel Macs, Linux and Windows.
- Browsers other than Chromium.
- Accuracy against a reference. The scores follow the published rules in `docs/analysis/scoring.md` and were checked against calculations by hand, not against another product.
