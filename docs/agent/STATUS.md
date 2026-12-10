# Development status

Updated 2026-12-10.

| Item | State |
|---|---|
| Current milestone | M0, under review. No milestone has been approved in the queue |
| Branch | `m0/hardening` |
| Contract version | 0, planning only |
| Tests on macOS, network and launchd included | 92 passed, 0 skipped |
| Tests on Linux (container) | 76 passed, 16 skipped: macOS sandbox, launchd and network cases |
| Claude reviews | Eight rounds, all FAIL. See `reviews/M0-REVIEW-LOG.md`. Findings are fixed or refuted. Round 9, on `6c096f5`, stopped at Claude's usage limit without a verdict |
| Codex review | Not done. Codex reached its usage limit |
| Live checks of both CLIs | Claude's passed on an earlier revision and must be repeated. Codex's not done |
| Next task | M1-CONTRACT, after the M0 gate |

Live queue state is local. Use `./lab status` and `./lab logs`.
