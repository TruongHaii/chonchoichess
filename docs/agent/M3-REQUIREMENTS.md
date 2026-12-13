# Milestone 3: requirements and evidence

Run everything with `sh scripts/verify-milestone 3`. It includes every check of milestones 1 and 2, the live tool
check on a real Chess.com game reviewed by the real Stockfish, and a report of the optional engines found. Results are
in `STATUS.md`.

| Requirement (section) | Evidence |
|---|---|
| Typed tool contract, registry allowlist, requirements in order, no cycles, cache key from versions and settings (7.1, 7.3) | `test_tools.py`, ADR 0005 |
| A plug-in joins the installed tools without changing them (7.6) | `test_tools.py::test_one_new_tool_joins_the_installed_ones_without_changing_them` |
| Instant tools in the request, engine tools in their own queue, cancel, time limit, old runs kept and compared (7.3, 7.6) | `test_tools.py`, `lab.test.tsx` |
| Centipawn loss, winning chance, accuracy, candidate lines, critical moments (7.2) | `test_tool_metrics.py`, `tests/live/tools.py` |
| Expected points from Stockfish WDL, with White's point of view checked (7.2, 7.6) | `test_tool_metrics.py`, `test_engine.py` with the real Stockfish |
| Candidate lines legal, the played move included, depth shown (7.6) | `test_tool_metrics.py`, `tests/live/tools.py` (move 10 of a real game) |
| Tactics: positive and negative cases, verified only by the engine line (7.2, 7.6) | `test_tool_tactics.py`, tried on the owner's 8 reviewed games |
| No forced recapture called Brilliant for its material alone (7.6) | `test_classification.py` |
| Positional features, opening with transpositions, phases, endgame (7.2, 7.6) | `test_tool_features.py` |
| Time management: increments, missing clocks, daily games, time on important positions (7.2, 7.6) | `test_tool_history.py`, `test_tools.py` |
| Trends: one set of versions, filters by time class, date and rating band, motifs, selection shown (7.2, 7.6) | `test_tool_history.py` |
| Engine comparison (LCZero), human difficulty (Maia), tablebase (Syzygy): setup, provenance, budgets, unavailable states (7.2, 7.4) | `test_optional_adapters.py`, `docs/analysis/optional-engines.md` |
| Estimated performance only from a validated model: split by player and date, baseline, MAE, interval, rejection (7.5) | `test_calibration.py`, `docs/analysis/calibration.md` |
| Playing style with sample sizes and intervals, unavailable below the minimum (owner addition) | `test_style.py`, `docs/analysis/style.md` |
| Tools tab: method, cost, limits, replay of lines, stored runs side by side (7.1) | `lab.test.tsx`, `review.spec.ts` |
| Player overview from stored tool results, with filters, sample sizes and what is missing (owner addition) | `dashboard.test.tsx`, `review.spec.ts` |
| No paid service in any P0 tool (7.6) | every P0 tool runs offline on stored reviews; `tests/live/tools.py` |

## Optional dependencies on the owner's Mac, 2026-12-13

| Dependency | State | Tests |
|---|---|---|
| LCZero and a network | Not installed | Stand-in tests pass; `test_real_lczero_searches_a_position` skipped by name |
| Maia networks | Not installed | Stand-in tests pass; `test_real_maia_gives_a_policy` skipped by name |
| Syzygy tables | Not installed | Stand-in tests pass; `test_real_tables_know_a_basic_win` skipped by name |
| Performance model | None: 14 rated examples in the owner’s data, at least 250 needed | `test_calibration.py` on synthetic examples only |

Stored reviews made before `pipeline_v4` have no WDL. Expected points says so (`NO_WDL`) until the game is reviewed again.
