# Product task queue

All tasks start pending and require the preceding milestone approval. The machine-readable queue contains the exact ownership boundaries and verification argv. The QA task for each milestone owns a cumulative scripts/verify-milestone command covering the acceptance cases below. Each implementation task adds the named test suite alongside the feature. Live evidence required by a gate must pass before release.

## M1-CONTRACT

Freeze v1 schemas and examples for health, errors, pagination, game, saved moves, analysis and SSE (sections 4.2–4.4). Pin compatible backend dependencies, test generation against the checked-in contract and document license provenance.

Owner codex. Dependencies M0 owner approval. Verify with `python3 -m pytest -q apps/api/tests/integration/test_contract.py`.

## M1-STORAGE

Migrate a fresh and existing SQLite DB transactionally, preserve UTC, player/game uniqueness, bookmarks and run versions. Test rollback, export, deletion, backup/restore and loopback origin restrictions.

Owner codex. Dependencies M1-CONTRACT. Verify with `python3 -m pytest -q apps/api/tests/integration/test_storage.py`.

## M1-IMPORT

Fetch only allowlisted public completed standard archives serially. Test 304, retry limits, 429, empty, offline, duplicate player associations and stable pagination. Limit PGN size/plies, reject unfinished or illegal input, preserve FEN, clocks, result and side.

Owner codex. Dependencies M1-STORAGE. Verify with `python3 -m pytest -q apps/api/tests/integration/test_import.py`.

## M1-WORKSPACE

Pin frontend packages and board asset licenses. Implement VI/EN entry, accessible three-panel shell, public profile switching, completed history, PGN import, all loading/error/empty states and mobile drawer as specified in section 2.

Owner claude. Dependencies M1-CONTRACT. Verify with `npm --prefix apps/web run test -- --run tests/workspace.test.tsx`.

## M1-BOARD

Check legal replay against golden FEN/SAN including black starts, castling, ep, underpromotion and draw. Keyboard, autoplay, flip, URL ply, clocks, copy and independent variation cursor agree.

Owner claude. Dependencies M1-WORKSPACE, M1-IMPORT. Verify with `npm --prefix apps/web run test -- --run tests/board.test.tsx`.

## M1-ENGINE

Bound real native Stockfish jobs by threads, queue and time. Verify root same-budget played/best and legal PV, typed White POV, mate, N+1 positions, cancellation, timeout, cache identity, partial restart and reconnectable SSE.

Owner codex. Dependencies M1-IMPORT. Verify with `python3 -m pytest -q apps/api/tests/integration/test_engine.py`.

## M1-SCORING

Implement sections 5.3–5.5 including ten ordered categories and evidence downgrades, ACPL, accuracy aggregates, opening transpositions, phase monotonicity and calibration availability. Test threshold edges, symmetry, missing scores, tactical exceptions and counters.

Owner codex. Dependencies M1-ENGINE. Verify with `python3 -m pytest -q apps/api/tests/unit/test_scoring.py`.

## M1-REVIEW

Wire actual jobs, cancel and cached snapshots. Board, graph, move table, category filter, phase and legal best-line detail share selected ply. Show coverage, signed mates, provenance and unavailable rating.

Owner claude. Dependencies M1-BOARD, M1-SCORING. Verify with `npm --prefix apps/web run test -- --run tests/review.test.tsx`.

## M1-QA

Run sections 5.6 and 9: fresh setup, real Chess.com and Stockfish, cold/warm cache, golden PGNs, desktop/mobile keyboard screenshots and restart. Record representative 20/80/160-ply latency and RSS, orphan checks, credits and benchmark baselines. Record revision, versions, pass/fail/skip counts and counterpart review. Owner approval required after integration.

Owner codex. Dependencies M1-REVIEW. Verify with `sh scripts/verify-milestone 1`.

## M2-DATES

Version query and calendar contracts per section 6. Convert inclusive IANA local dates to half-open UTC intervals. Test leap day, UTC+7, both Melbourne DST shifts, year edges and unknown dates.

Owner codex. Dependencies M1-QA. Verify with `python3 -m pytest -q apps/api/tests/unit/test_dates.py`.

## M2-COVERAGE

Fetch only relevant UTC months, keep partial/failed/stale distinct from zero. Calendar counts equal filtered rows across side/outcome/time class/opponent/status. Validate cursor filter/sort identity and dedupe pages.

Owner codex. Dependencies M2-DATES. Verify with `python3 -m pytest -q apps/api/tests/integration/test_calendar.py`.

## M2-CALENDAR

Implement keyboard month/range controls, quick filters, counts, coverage, group headers, unknown dates and retries. Persist per-player URL state including outside-filter selection and active jobs.

Owner claude. Dependencies M2-COVERAGE. Verify with `npm --prefix apps/web run test -- --run tests/calendar.test.tsx`.

## M2-QA

Run section 6.3 and M1 regressions, prove month-boundary archive requests and combined filters against fixture DB, demonstrate refresh, drawer and unchanged cached analysis. Record revision, versions, pass/fail/skip counts and counterpart review. Owner approval required after integration.

Owner codex. Dependencies M2-CALENDAR. Verify with `sh scripts/verify-milestone 2`.

## M3-REGISTRY

Implement typed plugin metadata, estimates, availability, run/result persistence, version/settings cache keys and cancellation. Register an isolated fixture plugin without editing existing implementations.

Owner codex. Dependencies M2-QA. Verify with `python3 -m pytest -q apps/api/tests/integration/test_registry.py`.

## M3-METRICS

Test cp loss, win chance, accuracy, normalized WDL expected points, candidate-lines and critical moments against typed fixtures including mates, missing WDL and played move outside top K.

Owner codex. Dependencies M3-REGISTRY. Verify with `python3 -m pytest -q apps/api/tests/unit/test_metric_tools.py`.

## M3-FEATURES

Verify tactics with defense PVs and positive/negative examples. Implement positional features, opening continuations, phase and endgame evidence. Separate static estimates from verified tactics and exact probes.

Owner codex. Dependencies M3-REGISTRY. Verify with `python3 -m pytest -q apps/api/tests/unit/test_position_tools.py`.

## M3-HISTORY

Derive think time only when clock/increment/delay support it. Test missing clocks and compare player trends to compatible scoped DB samples with displayed selection bias.

Owner codex. Dependencies M3-REGISTRY. Verify with `python3 -m pytest -q apps/api/tests/integration/test_history_tools.py`.

## M3-ADAPTERS

Provide real LCZero, Maia and Syzygy adapters with configuration, provenance, prerequisites, budgets, legal outputs and unavailable tests. Exercise available installations and record each missing dependency.

Owner codex. Dependencies M3-REGISTRY. Verify with `python3 -m pytest -q apps/api/tests/integration/test_optional_adapters.py`.

## M3-CALIBRATION

Implement empirical performance-rating workflow using licensed labeled inputs, time and player splits, naive baseline, MAE, uncertainty and out-of-distribution rejection. Supply model card and explicit unavailable state without validation artifact.

Owner codex. Dependencies M3-HISTORY. Verify with `python3 -m pytest -q apps/api/tests/unit/test_calibration.py`.

## M3-LAB

Render all section 7.2 tools, methods, cost and limitations; compare preserved real runs, replay PVs/overlays, exercise actual preset budgets and cancellation with no paid P0 dependency.

Owner claude. Dependencies M3-METRICS, M3-FEATURES, M3-HISTORY, M3-ADAPTERS, M3-CALIBRATION. Verify with `npm --prefix apps/web run test -- --run tests/lab.test.tsx`.

## M3-QA

Run section 7.6, verify every P0 tool on relevant inputs, run installed optional integrations separately, document each unavailable dependency with setup and test paths, run M1/M2 suites. Record revision, versions, pass/fail/skip counts and counterpart review. Owner approval required after integration.

Owner codex. Dependencies M3-LAB. Verify with `sh scripts/verify-milestone 3`.

## M4-CONTEXT

Build bounded per-game/run/ply evidence packets with FEN, legal moves, score POV, PV, provenance, clocks, phase and tools. Reject stale or cross-player/game/run references.

Owner codex. Dependencies M3-QA. Verify with `python3 -m pytest -q apps/api/tests/unit/test_coach_context.py`.

## M4-PROVIDER

Implement deterministic bilingual fallback plus local model adapter, consent for optional providers, validated timeouts, limits, cancellation and privacy. Keep secrets out of logs, client and exports.

Owner codex. Dependencies M4-CONTEXT. Verify with `python3 -m pytest -q apps/api/tests/integration/test_coach_provider.py`.

## M4-VALIDATE

Validate section 8.4 response schema and each legal line, score, side, mate and evidence ID. Handle prompt injection, unknown assertions and invalid JSON with bounded correction then grounded fallback.

Owner codex. Dependencies M4-PROVIDER. Verify with `python3 -m pytest -q apps/api/tests/unit/test_coach_validation.py`.

## M4-TRAINING

Persist scoped threads, study plans and training items from real reviewed games. Test clearing history, accepted alternate lines, sample sizes, reveal gating and persistence.

Owner codex. Dependencies M4-VALIDATE. Verify with `python3 -m pytest -q apps/api/tests/integration/test_training.py`.

## M4-COACH

Implement localized explanation/chat, level, move/game scopes, verified line replay, practice with hints/reveal and personal study plan. Discard stale responses when switching ply/run.

Owner claude. Dependencies M4-TRAINING. Verify with `npm --prefix apps/web run test -- --run tests/coach.test.tsx`.

## M4-QA

Run section 8.5, real local LLM in VI/EN, rubric for at least ten questions, invalid-answer recovery and fallback; complete section 11 fresh install to post-restart walkthrough, all prior regressions and release evidence. Record revision, versions, pass/fail/skip counts and counterpart review. Owner approval required after integration.

Owner codex. Dependencies M4-COACH. Verify with `sh scripts/verify-milestone 4`.
