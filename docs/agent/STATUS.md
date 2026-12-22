# Development status

Updated 2026-12-13.

| Item | State |
|---|---|
| Milestone 0 | Built. See the result of the last round in `reviews/M0-REVIEW-LOG.md`. Not approved by the owner yet |
| Milestone 1 | Built and checked on `m1/integration`. Waits for the owner's acceptance |
| Milestone 2 | Built and checked on `m2/integration`: calendar, periods, filters, time class beside the refresh button, Lichess. Waits for the official round and the owner's acceptance |
| Milestone 3 | Built on `m3/integration`, started on the owner's word of 2026-12-13 before milestones 1 and 2 were accepted. Evidence in `M3-REQUIREMENTS.md`. Waits for its official checks, both reviews and the owner's approval |
| Contract version | v1, `contracts/openapi.json` |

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

- Intel Macs, Linux and Windows.
- Browsers other than Chromium.
- Accuracy against a reference. The scores follow the published rules in `docs/analysis/scoring.md` and were checked against calculations by hand, not against another product.
