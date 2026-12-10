# Chess Position Lab

Milestone 0 provides a local development coordinator. The product roadmap and release criteria live in CHESS_POSITION_LAB_MASTER_SPEC.md. See docs/agent/HANDOFF.md for bootstrap verification.

## Operate the coordinator

Use a clean dedicated checkout on the intended integration branch. Setup records that branch in the private journal. Requires Python 3.9+, Git with a configured commit identity, Codex CLI with ChatGPT login and Claude Code with a first-party subscription login. Use subscription accounts with additional paid usage turned off. Setup checks the installed commands and login method. No API keys or pip packages are needed for M0.

| Command | Effect |
|---|---|
| `./lab setup` | Check local capabilities and initialize or reopen state. |
| `./lab start` | Run eligible tasks serially in the foreground until the next gate, cooldown or blocker. |
| `./lab status` | Display milestone, mode, jobs, attempts and integrated revisions. |
| `./lab pause` / `./lab stop` | Suspend dispatch at the next checkpoint. The current bounded operation can finish. |
| `./lab resume` | Continue from saved state. Cooldown deadlines still apply. |
| `./lab approve N` | Owner reviews evidence for completed milestone N and types APPROVE MN in a terminal. Unlocks the next milestone. |
| `./lab reject N` | Owner types REJECT MN and records rejection at the current gate. |
| `./lab logs` | Read the timestamped decision and integration journal. |
| `./lab test` | Run offline scheduler, worker, manifest and service tests in disposable repositories. |
| `./lab dev` | Start scripts/dev through sh once the M1 server is delivered. During bootstrap this command reports availability. |

Run setup before enabling unattended execution. To preview the macOS LaunchAgent use `python3 scripts/launch_agent.py print`. The optional `install` and `uninstall` arguments register or remove it for the current login session. It checks every minute, honors persistent pause and stop, and waits at gates. Run `python3 scripts/live_smoke.py` for the disposable real CLI round trip. Each live invocation consumes normal subscription usage.

## Recovery and review

Git's common directory contains chess-lab/queue.sqlite, the runner lock and workers/<task>/ checkpoints, worktrees and verified.json evidence. Keep this local directory private. Back up the entire checkout including Git metadata while stopped. A fresh clone starts gated at M0. Running status reports task commits, and git show displays each accepted change. Intermediate branches preserve failed work for diagnosis.

After an interruption, use resume on the same checkout. The coordinator reconciles verified commits and fast-forwards once. Provider limit responses defer the current stage for at least one hour. Automatic retries require periodic service ticks. Three failed attempts block the task. Inspect the task checkpoint, reviewer feedback and failing command before using resume and typing RETRY followed by the task ID to grant a fresh bounded budget. Verification commands run as the local operator. Review the versioned queue and use a dedicated development account for unattended work. Keep diagnostics and provider output out of Git. Worktrees support text edits and review diffs up to 200 KB.

The release operator integrates reviewed changes into main under section 11 of the spec. Automatic dispatch never pushes, deploys or approves a release.
