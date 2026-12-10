# Milestone 0 implementation and testing report

Review branch `bootstrap/m0` against baseline `0ce34ac`. Obtain the exact review SHA with `git rev-parse bootstrap/m0`. Ownership rests with the bootstrap coordinator. No product schemas, database migrations or website features have shipped.

## Implementation

| Area | Implementation and evidence |
|---|---|
| Architecture and workflow | ADR 0001, identical contributor instructions, 27 dependency-ordered tasks, each with an assigned agent, allowed paths, acceptance and a verification command. |
| Dispatch and approvals | automation/control.py stores job stages and timestamped operator decisions in SQLite. Only interactive approval of the current milestone can advance dispatch. Owner reviews the completed milestone before using this command. |
| Agent isolation | automation/worker.py runs read-only Codex and restricted Claude through supported CLIs. The coordinator applies scoped text changes in a dedicated branch and asks the other agent to review the candidate diff. |
| Verification and recovery | Candidate commit, base, task hash, review phase, verification argv, result and output digest are recorded. Restart can resume a candidate awaiting review and reconcile fast-forward integration. Failed reviews and tests feed the next repair attempt. |
| Operations | The root lab entry point provides setup, start, status, pause, resume, approve, reject, stop, logs, test and dev. Optional user launchd configuration and Linux/macOS GitHub Actions workflow are included. |

## Executed checks

- Read the supplied spec and inspected the initial checkout. Only the spec was tracked. The five reference screenshots and prototype archive were unavailable.
- Confirmed Git 2.50.1, Python 3.14.6, codex-cli 0.175.0 and Claude Code 2.1.341 locally. Checked CLI help and authentication. Both providers authenticated through subscription accounts. The worker constructs a minimal environment and does not configure paid APIs.
- Ran `./lab test` on macOS. All 19 tests passed. The fixtures invoke actual Git and SQLite. They substitute agent responses or the worker at defined boundaries. Coverage includes the closed initial and subsequent gates, typed confirmation, rejection, scope enforcement, malformed outputs, failed review, failed verification, bounded repair, quota deferral, scheduled resume, process interruption and idempotent integration.
- Ran `python3 automation/live_smoke.py` against a disposable Git repository. Real Codex produced the file change, real Claude reviewed it, and a separate process verified exact file bytes. First verified fixture commit was 0e993acd0147e96f3b29689934987a2a280a644b. A separate read-only prompt also returned PASS from each provider.
- Repeated the real smoke with worktrees inside private Git metadata. One invocation received a non-PASS review and stopped. A fresh invocation verified commit cb63a47fdff8c1b85d62e0c48a6d67ed3a3aea94 in that layout. The prior rejected candidate was never integrated.
- Ran `./lab setup` on the project checkout. It recorded bootstrap/m0, milestone 0 and zero jobs. The production approval command has never been issued.
- The launch service plist was generated and parsed in tests. Continuous service installation is opt-in. Actual quota exhaustion was simulated to preserve the subscriptions.

## Independent Claude Code review

Inspect the complete diff from the baseline. Run ./lab test from a fresh checkout. Review the checkpoint around the interval between verification, Git fast-forward and the SQLite commit. Inspect the path validator, subprocess environment, task verification commands and typed owner gate. Confirm each ledger item's planned evidence covers the corresponding spec sections. Record findings with file, risk, reproduction and suggested regression. Leave the integration checkout gated while evaluating.

The trust boundary is a local owner-operated development machine. Test commands run under the development account. The CLI isolation is for edits and review, and the local operator controls Git and the journal. The generic credential checks supplement owner review. Large changes may need smaller tasks because the worker currently accepts text and limits diff size. Product integration tests, browser walkthroughs, and optional provider installations belong to the corresponding approved product milestones.
