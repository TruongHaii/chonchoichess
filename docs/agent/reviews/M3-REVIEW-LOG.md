# Milestone 3 review log

## Official round on `ecb47ce`, 2026-12-14

`./lab verify 3` passed (`sh scripts/verify-milestone 3` and `./lab test`: 163, 2 skipped). Evidence: `68fdace` on
`m3/integration`. Both reviews failed. Held for the owner, not repaired, as the owner asked:

| Point | By | State |
|---|---|---|
| `runner.py:222-224`: a newer single-move tactics run replaces the whole-game run of the same review in player history | Claude and Codex | Held |
| `history.py:170-179`: performance trends average Quick, Standard and Deep reviews together; the rows omit the preset | Claude and Codex | Held |
| `history.py:203-211`, `metrics.py`, `tactics.py`: several tools store a run with out-of-range or non-numeric settings instead of refusing it with `422 TOOL_SETTINGS` | Claude and Codex | Held |
| `test_optional_adapters.py:180-204`: the ordinary test run reads optional Syzygy, Maia and LCZero paths from the environment without a separate opt-in | Codex | Held |
| `runner.py:75-94`: the engine-tool queue has no admission limit | Codex | Held |
| `runner.py:247-274`, `optional.py:64-80`: a failed LCZero start or UCI timeout leaves the run marked running | Codex | Held |
| `runner.py:75-83, 126-135`: game-scoped cache keys omit the game id, so the same PGN imported twice can share a run | Codex | Held |
| `metrics.py:207-223`: expected points use consecutive positions instead of best against played at the same position | Codex | Held |
| `adapters.py:58-70`: the tablebase tool ignores the halfmove clock of successor positions near the 50-move limit | Codex | Held |
| `ToolsTab.tsx:38, 49, 65-70`: switching back to All can start an idle Deep Check again | Codex | Held |
| `ToolsTab.tsx:49, 103-120`: after switching moves, a running move-scoped engine run has no cancel control | Codex | Held |
| `control.py:334-342, 415-421`: the gate records `3 skipped` without the names of the skipped tests | Codex | Held |
