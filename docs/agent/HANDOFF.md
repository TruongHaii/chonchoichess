# Milestone 1 handoff

| | |
|---|---|
| Task | M1, all tasks from `M1-CONTRACT` to `M1-QA` |
| Branch | `m1/integration`, on top of `m0/hardening` |
| Built | Directly in the worktree `../chess-m1`, not by the coordinator. The owner allowed it on 2026-12-11 |
| Contracts | v1, new |
| Migrations | `0001`, creates the database |

## What exists

API with import, storage, engine jobs, scoring and live events in `apps/api`. Website in `apps/web`. Browser and live checks in `tests/`. Scripts for setup, start, checks and backup in `scripts/`. Requirements with their evidence are in `M1-REQUIREMENTS.md`, choices in `docs/adr/0003-milestone-1-choices.md`.

## How to check it

`sh scripts/setup`, then `sh scripts/verify-milestone 1`. About two minutes. Needs the internet, Stockfish and the test browser.

## Known limits

- A standard review of a 40-move game takes about 4 minutes on an M3. The quick level takes about 20 seconds.
- A search that stops at its time limit can give a slightly different result in another run.
- There is no estimated performance until a calibrated model exists (milestone 3).
- Chess960 and other variants are left out and counted.
- `docs/agent/completed.json` does not list the M1 tasks. The integrator adds them after the owner's acceptance.

## Next

The owner tries the app and accepts or rejects milestone 1. Milestone 2 starts only after that.
