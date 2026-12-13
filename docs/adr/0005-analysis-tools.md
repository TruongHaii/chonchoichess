# 0005 Analysis tools of milestone 3

Accepted on 2026-12-13 for `m3/integration`. The owner started milestone 3 before accepting milestones 1 and 2.

| Choice | Reason |
|---|---|
| Tools run in worker threads with a cancellation flag, not as coroutines (section 7.4 sketches `async def run`) | The app has no event loop in its workers, and engine work is blocking. The flag gives the same cancel and timeout behaviour |
| Only the tools listed in `app/tools/__init__.py` exist. A test can hand its own list to `create()` | Section 7.4: an allowlist, no uploaded code. A new tool is a registration, a renderer, tests and documentation |
| A tool declares the tools it requires. The registry orders them, refuses cycles and unknown names at start | One wrong registration stops the app at once instead of failing in front of the user |
| The cache key holds the inputs (game text, review id, half-move, reviewed games of a player), the settings, and the versions and settings of every required tool | A new review, version or setting gives a new result, old ones stay for comparison |
| Completed and partial results are reused. Unavailable, failed and cancelled runs are kept as records but never reused | Installing an engine or asking again tries again |
| Tool results live in their own table `tool_run`, deleted with their game, player or review | Tools never change the review of milestone 1 |
| Instant tools answer in the request. Engine tools wait in a queue of their own, with the job time limit as a hard limit | The page shows quick results at once and keeps a deliberate button for expensive work |
| A tool that needs a review uses the newest complete review of the game, or the one the request names | Results say which review they come from |

## Settings are checked before a run is stored

`validate(settings)` raises `ValueError` for a value out of range. The request is refused with `422 TOOL_SETTINGS`
before anything is stored or queued, also for engine tools, so a bad budget never waits in the queue.

## Optional engines

LCZero, Maia and Syzygy are found through `CHESS_LAB_LC0`, `CHESS_LAB_LC0_WEIGHTS`, `CHESS_LAB_MAIA` and
`CHESS_LAB_SYZYGY`. Each tool opens its engine or tables for one run and closes them. Setup: `docs/analysis/optional-engines.md`.

