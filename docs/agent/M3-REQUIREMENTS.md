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
| Review levels Quick, Standard and Deep (depth 24, five lines, 30 s a position); Deep needs a tick each time (owner addition) | `test_tools.py::test_a_deep_review_really_searches_deeper_and_wider`, `lab.test.tsx` |
| Deep check: the critical moments searched again far deeper, beside the stored result, without changing the review (owner addition) | `test_tools.py::test_the_deep_check_searches_the_critical_moments_again_and_changes_no_review`, `lab.test.tsx` |
| Tool sets: Deep, Multi-engine (LCZero, Syzygy), Human/coach (Maia); a set runs only its installed tools and names the missing ones (owner addition) | `lab.test.tsx` |
| Positional features and tactic squares shown on the board, only on their own position (owner addition) | `test_tool_features.py::test_the_board_can_show_what_each_feature_counts`, `lab.test.tsx` |
| Counterplay after a tactic: checks, captures with their value, undefended pieces, mate in one (owner addition) | `test_tool_tactics.py`, `lab.test.tsx` |
| History range for every player tool: local days in the chosen time zone, end time, rating band; unrated games excluded by a band (owner addition) | `test_tool_history.py::test_one_history_range_for_every_player_tool`, `test_local_days_are_turned_into_moments_on_the_server`, `dashboard.test.tsx` |
| Each tool card says the question it answers and an illustrative example marked as not the player's game (owner addition) | `lab.test.tsx` |
| Read-only resource page: engine, settings with their variables, levels, queues, storage, optional parts (owner addition) | `test_tools.py::test_the_resource_panel_says_what_this_mac_gives_the_analysis`, `dashboard.test.tsx` |
| No paid service in any P0 tool (7.6) | every P0 tool runs offline on stored reviews; `tests/live/tools.py` |

## Optional dependencies on the owner's Mac, 2026-12-13

| Dependency | State | Tests |
|---|---|---|
| LCZero and a network | Not installed | Stand-in tests pass; `test_real_lczero_searches_a_position` skipped by name |
| Maia networks | Not installed | Stand-in tests pass; `test_real_maia_gives_a_policy` skipped by name |
| Syzygy tables | Not installed | Stand-in tests pass; `test_real_tables_know_a_basic_win` skipped by name |
| Performance model | None: 14 rated examples in the owner’s data, at least 250 needed | `test_calibration.py` on synthetic examples only |

Stored reviews made before `pipeline_v4` have no WDL. Expected points says so (`NO_WDL`) until the game is reviewed again.
