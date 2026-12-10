# Chess Position Lab

Milestone 0 provides a local development coordinator. The product roadmap and release criteria live in CHESS_POSITION_LAB_MASTER_SPEC.md. See docs/agent/HANDOFF.md for bootstrap verification.

## Operate the coordinator

Use a clean dedicated checkout. Requires macOS for unattended work (agent-written code runs in the macOS sandbox), Python 3.9+, Git with a commit identity, Codex CLI with ChatGPT login and Claude Code with a subscription login. Turn off additional paid usage on both accounts. No API keys are needed.

| Command | Effect |
|---|---|
| `./lab setup [--branch NAME]` | Check the CLIs, create local state and set the integration branch. |
| `./lab start` / `./lab resume` | Run eligible tasks until the next gate, cooldown or blocker. After a block, type RETRY and the task ID for a fresh repair budget. |
| `./lab status` / `./lab logs` | Show milestone, mode, the reason for any stall, provider availability, owed reviews and the decision journal. |
| `./lab pause` / `./lab stop` | Suspend dispatch after the current stage. |
| `./lab discard TASK` | Owner drops a stuck candidate. Its `work/` branches remain. |
| `./lab verify N` | Run every coordinator test and the milestone checks on this Mac, and write `docs/agent/evidence/mN.json`. Commit the file. |
| `./lab review N --by codex` | Ask one provider for an independent release review of the code and its recorded checks. Run `verify` and commit first. Commit the updated evidence. |
| `./lab approve N` / `./lab reject N` | Owner decision in a terminal. Approval needs matching evidence for the committed code. A missing provider review must be accepted by name in the typed phrase. |
| `./lab test` | Offline tests of the coordinator. `LAB_TEST_NETWORK=1` adds dependency installs and `LAB_TEST_LAUNCHD=1` adds the checks that touch your login session: a temporary real service and an attempt to open a script from the sandbox. No gate uses that option: if you kill it midway, remove `local.chess-position-lab.test-*` with `launchctl bootout` and delete its file in `~/Library/LaunchAgents`. |
| `./lab dev` | Start the application (Milestone 1). |

### How a task runs

1. The owner of the task proposes file edits in a disposable worktree. Agents have read-only tools. The coordinator validates paths, secrets and scope, and generates lock files.
2. The exact commit is exported to a temporary folder. Locked dependencies are installed, then verification runs without internet, home folder, keychain or coordinator access.
3. The counterpart reads the commit and the verification output and returns a structured verdict.
4. A pass is fast-forwarded. Any defect goes back to the implementer with the reason, at most three times.

### When an agent is unavailable

A usage limit marks only that provider as away until its reset time. The other agent continues from the same checkpoint and covers both roles in separate sessions. Such tasks are listed under `cross_reviews_owed`. When the provider returns, it reviews them before new work starts, and a finding reopens the task. If both are limited, the coordinator sleeps until the first reset. This works the same in both directions.

### Background service

`python3 automation/launch_agent.py install` checks every minute, confirms one real tick, and removes itself if that fails. macOS blocks background jobs from Documents, Desktop, Downloads and iCloud, so clone the repository elsewhere first, for example `~/Developer`. `uninstall` removes the service. Errors go to `chess-lab/service.log` inside the Git directory.

### Recovery

State lives in `chess-lab/` inside the Git common directory: the queue, checkpoints and one record of the running child process. After a crash, run `./lab resume`. It stops any leftover agent, then continues from the last finished stage. Three interruptions without a result block the queue. If the integration branch moves during a task, the task restarts on the new base. Tasks completed by hand are listed in `docs/agent/completed.json` and are not repeated.

Dispatch never pushes, deploys, or approves a milestone.

## Local-first

Everything runs on your Mac. GitHub is only for source control, versions and backup, so no check waits for a remote runner. The gates are local and mandatory: `./lab verify N` runs the full coordinator tests and the milestone checks, `./lab review N` records an independent review, and `./lab approve N` refuses without both. Production deployment is out of scope until all four milestones are approved.
