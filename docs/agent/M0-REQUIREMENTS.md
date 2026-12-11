# Milestone 0 requirements

The master specification starts at M1. These are the owner's M0 objectives and rules, from the kickoff request of 2026-12-10.

| # | Objective | Where it is met | Checked by |
|---|---|---|---|
| 1 | Project architecture and development environment | `docs/adr/0001-local-architecture.md`, `README.md` | Review |
| 2 | Consistent `AGENTS.md` and `CLAUDE.md` | Identical files | `test_plan.py` |
| 3 | Four milestones as tasks with dependencies and acceptance criteria | `docs/agent/tasks.json`, `TASKS.md` | `test_plan.py` |
| 4 | Persistent queue, progress, decision log, handoffs, approval records | `.git/chess-lab/queue.sqlite`, `docs/agent/` | `test_coordinator.py` |
| 5 | Orchestrator for the Codex and Claude Code CLIs | `automation/control.py`, `providers.py` | `test_coordinator.py`, `live_smoke.py` |
| 6 | Branch and worktree isolation | `automation/worker.py` | `test_coordinator.py`, `test_units.py` |
| 7 | Automatic cross-agent review | `automation/worker.py` | `test_coordinator.py`, `live_smoke.py` |
| 8 | Automated testing, debugging and bounded repair | `automation/worker.py`, `sandbox.py` | `test_coordinator.py`, `test_units.py` |
| 9 | Checkpoints, context and crash recovery, quota-aware resume | `automation/control.py`, `processes.py` | `test_coordinator.py` |
| 10 | Optional macOS background service | `automation/launch_agent.py` | `test_service.py` |
| 11 | Human approval gates between milestones | `automation/control.py`, `evidence.py` | `test_coordinator.py` |
| 12 | ~~GitHub Actions~~ Replaced on 2026-12-10 by mandatory local gates: `./lab verify N`, review and approval | `automation/control.py`, `evidence.py` | `test_coordinator.py`, `test_plan.py` |
| 13 | Commands: setup, start, status, pause, resume, approve, reject, stop, logs, test, dev | `lab` | `test_coordinator.py` |

Rules: verify CLI versions, permissions and login first. No usage-limit bypass, no paid API billing, no disabled safeguards. Never commit credentials or sensitive logs. Agents never edit the same working directory at once. No endless repair loops. No task is complete without verification evidence. No milestone starts without the owner's approval.

Added on 2026-12-10: everything runs on the owner's Mac and GitHub is only source control, versioning and backup. No hosted or self-hosted runners, cloud infrastructure or production deployment until all four milestones are complete and explicitly approved. See section 0.1 of the specification.

Added on 2026-12-10: when one agent is unavailable the other covers its work, in both directions, and the missing cross-review is done when the agent returns.
