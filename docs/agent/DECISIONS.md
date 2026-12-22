# Project decisions

- Adopt the application boundaries in docs/adr/0001-local-architecture.md. Dependency versions for the website will be pinned during its first approved task.
- Run one writer at a time. Give the counterpart an independent detached checkout and the candidate diff. Fast-forward only after a passing verdict and task-specific test.
- Keep provider sessions, diagnostics, private evidence and owner decisions local. The project journal lives alongside Git metadata so worktree edits cannot accidentally stage it.
- Persist explicit owner transitions by milestone, revision and UTC timestamp. Background service ticks never invoke approval. A new clone requires fresh approval.
- Stage bootstrap work on bootstrap/m0, with the rework on m0/hardening. Only the owner can authorize advancement after independent review.
- Confine agent-written code with the macOS sandbox and refuse to verify where it is missing. Other isolation would need containers or virtual machines.
- Let one agent cover both roles while the other is limited (owner request, 2026-12-10). The cross-review stays owed, and an approval without it must say so.
- Bind gate evidence to a digest of the code. Evidence for another revision does not count.
- Keep commits and pull requests free of agent attribution (owner request, 2026-12-10).
- Run everything on the owner's Mac and use GitHub only for source control, versions and backup (owner request, 2026-12-10). See ADR 0002. Production waits for the approval of all four milestones.
- Serve a public copy of the site from the owner's Mac through a Cloudflare tunnel as milestone 5 (owner request, 2026-12-15): its own database and port, a private cookie per browser, no owner actions and no AI guide, limits per visitor and address, visitor data forgotten after 30 days. No rented server; the only cost is the domain. It opens to the public only after milestone 5 passes its gate. See docs/agent/M5-PLAN.md and docs/public-site.md.
- Fit the game accuracy to Chess.com's published game accuracies (owner request, 2026-12-22). This replaces the spec's rule that accuracy v1 is the volatility-weighted and harmonic blend, and its exclusion of score reproduction, for accuracy only. Chess.com's formula is secret, so the numbers come close but are not the same; the site says so and never shows them as Chess.com's. Chess.com's own numbers are not fetched or shown. Old reviews are recalculated from their stored evaluations as new reviews beside them (`scripts/rescore`). See docs/analysis/accuracy-fit.md.
