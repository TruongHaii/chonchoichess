# Development status

Updated 2026-12-10.

| Item | State |
|---|---|
| Current milestone | M0, under review. No milestone has been approved in the queue |
| Branch | `m0/hardening` |
| Workflow | Local-first since 2026-12-10, see ADR 0002. No remote CI |
| Contract version | 0, planning only |
| Tests on macOS, network and launchd included | 110 passed, 0 skipped |
| Tests on Linux (container, optional) | 76 passed, 16 skipped on `6c096f5`. Not run since |
| Claude reviews | Eleven rounds, all FAIL. See `reviews/M0-REVIEW-LOG.md`. Findings are fixed, refuted or accepted there. Round 12 is due |
| Codex review | Two full rounds, both FAIL, all findings handled. Due again with round 12 |
| Live checks of both CLIs | Claude's passed on an earlier revision and must be repeated. Codex's not done |
| Next task | M1-CONTRACT, after the M0 gate |

Live queue state is local. Use `./lab status` and `./lab logs`.
