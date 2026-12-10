# Development status

Updated 2026-12-10.

| Item | State |
|---|---|
| Current milestone | M0, under review. No milestone has been approved in the queue |
| Branch | `m0/hardening` |
| Workflow | Local-first since 2026-12-10, see ADR 0002. No remote CI |
| Contract version | 0, planning only |
| Tests on macOS, network and launchd included | 118 passed, 0 skipped |
| Tests on Linux (container, optional) | 76 passed, 16 skipped on `6c096f5`. Not run since |
| Claude reviews | PASS in rounds 12 and 13. See `reviews/M0-REVIEW-LOG.md`. The official one follows `./lab verify 0` |
| Codex review | Four full rounds, all FAIL, all findings handled. The official one follows `./lab verify 0` |
| Live checks of both CLIs | Claude's passed on an earlier revision and must be repeated. Codex's not done |
| Next task | M1-CONTRACT, after the M0 gate |

Live queue state is local. Use `./lab status` and `./lab logs`.
