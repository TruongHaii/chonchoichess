# Milestone 0 handoff

| | |
|---|---|
| Task | M0, development coordinator. Requirements in `M0-REQUIREMENTS.md` |
| Branch | `m0/hardening`, from `bootstrap/m0` at `e3da20f` |
| Agents | Codex wrote `e3da20f` and part of the hardening, then reached its usage limit. Claude Code took over as backup on 2026-12-10 |
| Contracts and migrations | None. No website code |

## What changed since `e3da20f`

The first independent review rejected `e3da20f` (`reviews/M0-REVIEW.md`). The coordinator was then reworked:

- Candidate verification runs in a macOS sandbox without the home folder, coordinator state, other processes' environment, the owner's terminals, local sockets, launchd or preferences. Dependencies are installed from generated, hashed lock files.
- A task goes through implement, verify, review and accepted. Any defect returns to implement with the findings. Attempts, provider errors, crashes and limits are all bounded.
- A child process is recorded before it starts, so the next run stops whatever a crash left.
- Usage limits are tracked per provider. The available agent covers both roles and the missing cross-review is owed. It runs when the agent returns, and a rejection reopens the task.
- A gate needs evidence bound to the exact code, with every check passing. A check fails until it reports. A missing provider review must be accepted by name in the approval phrase.
- `docs/agent/completed.json` lists tasks finished outside the queue.

## How to check it

`./lab test` runs the suite. `LAB_TEST_NETWORK=1 LAB_TEST_LAUNCHD=1 ./lab test` adds real dependency installs and a real launchd service. `./lab verify 0` also calls both real CLIs. `./lab review 0 --by codex` asks for a review. Results are in `evidence/m0.json` once collected.

## Known limits

- Task verification needs the macOS sandbox. Linux runs the coordinator tests only, and skips the sandbox ones.
- A launchd job cannot read `~/Documents`. The background service needs a checkout elsewhere, and is not installed.
- Sleep and reboot recovery of the service have not been tested on a real machine.
- The older coordinator in `bootstrap/m0` cannot open a queue that this version has upgraded.

## Checkpoint, 2026-12-10 17:30 (Asia/Ho_Chi_Minh)

Both agents are at their usage limits: Codex until about 19:17, Claude until about 19:20. Code is complete up to `6c096f5` and no finding is open. No passing review exists, so M0 is not accepted and PR #2 must not be merged.

M1 was started too early and is paused. The local worktree `../chess-m1` (branch `m1/integration`) holds uncommitted scoring, classification, opening and phase rules with 35 passing tests. Keep it, and continue there after the gate.

## Next

1. Independent reviews by Claude and by Codex, the latter once its limit resets.
2. `./lab verify 0`, then commit the evidence.
3. The owner runs `./lab approve 0`. M1 starts with `M1-CONTRACT`.
