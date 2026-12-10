# 0002 Local-first development

Accepted on 2026-12-10 by the owner. Supersedes the hosted CI of M0.

**Context.** M0 ran the coordinator tests on GitHub-hosted Linux and macOS runners. macOS jobs waited up to 15 minutes and sometimes never started. The product is a personal application for one Mac, and the hosted runs could not exercise the sandboxed verification with both subscription CLIs.

**Decision.** All development, tests, orchestration, engine analysis, storage and the website run on the owner's Mac. GitHub keeps source, versions and backup. The workflow file is removed, and `.github` is closed to agents. What hosted CI checked is now part of every gate: `./lab verify N` runs the coordinator tests, with the network cases, for each milestone. The test of a real launchd service stays opt-in, because a killed run could leave its job in the login session.

**Consequences.** A push is a backup and proves nothing. Evidence in `docs/agent/evidence/` does, because it is bound to the code it was produced from. Linux is no longer checked routinely. The last container run, on `6c096f5`, passed 76 tests and skipped 16. Cloud infrastructure, self-hosted runners and production deployment wait until all four milestones are complete and explicitly approved.
