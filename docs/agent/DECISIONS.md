# Project decisions

- Adopt the application boundaries in docs/adr/0001-local-architecture.md. Dependency versions for the website will be pinned during its first approved task.
- Run one writer at a time. Give the counterpart an independent detached checkout and the candidate diff. Fast-forward only after a passing verdict and task-specific test.
- Keep provider sessions, diagnostics, private evidence and owner decisions local. The project journal lives alongside Git metadata so worktree edits cannot accidentally stage it.
- Persist explicit owner transitions by milestone, revision and UTC timestamp. Background service ticks never invoke approval. A new clone requires fresh approval.
- Stage bootstrap work on bootstrap/m0. Only the owner can authorize advancement after independent review.
