# Development status

Updated 2026-12-11.

| Item | State |
|---|---|
| Milestone 0 | Built. See the result of the last round in `reviews/M0-REVIEW-LOG.md`. Not approved by the owner yet |
| Milestone 1 | Built and checked on `m1/integration`. Waits for the owner's acceptance |
| Milestone 2 | Not started. Needs the owner's approval |
| Contract version | v1, `contracts/openapi.json` |

## Last checks of milestone 1

`sh scripts/verify-milestone 1` in a new clone, after `sh scripts/setup`, and again in the sandbox of the gate:

| Check | Result |
|---|---|
| API, engine, scoring, storage | 157 passed, 0 skipped |
| Website | 90 passed |
| Browser, with the real Stockfish | 7 passed |
| Real Chess.com and Stockfish, restart and killed app | 15 passed |
| Coordinator (`./lab test`) | 145 run, 143 passed, 2 opt-in launchd tests skipped |

Versions: macOS 26.6.2 on Apple M3, Python 3.14.6, Node.js 25.0.0, Stockfish 19. Times and memory are in `docs/analysis/benchmark.md`.

## Not verified

- Intel Macs, Linux and Windows.
- Browsers other than Chromium.
- Accuracy against a reference. The scores follow the published rules in `docs/analysis/scoring.md` and were checked against calculations by hand, not against another product.
