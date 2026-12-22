# Milestone 1 review log

## Round 1, on `9848a47`

All checks passed. Claude and Codex both answered FAIL. Every point was confirmed in the code and fixed on 2026-12-11. Each change of behaviour has a test that failed before.

Claude:

1. "Look for new games" never found a month that began after the import, or the rest of a month that was not over. It now reads the month list and downloads both.
2. A damaged database could not be replaced by a backup. It is now moved aside and kept.
3. Automatic play stood still while a review was running.
4. A finished review could look stopped after a visit to another game.
5. Opening a game while a review wrote its results could fail. Writers now take their lock before they read.
6. Saved moves of games from a custom position had wrong numbers.
7. The offline notice stayed after the connection was back.
8. An automatically saved move came back after its removal when the game had several reviews.
9. `STATUS.md` was still about milestone 0.

Codex:

1. The benchmark read the process list of the whole computer. It now asks only about its own processes.
2. A PGN whose header and move text give different results was accepted. It is refused.
3. The same PGN as a Chess.com game and as a study game shared one review, which only one of them could show. Each game has its own.
4. A review with ungraded moves was not marked provisional and was reused. It is marked, and the next request starts a new one.
5. A review that failed before its first move left no trace on the page. The reason is shown now.
6. After a comparison of two moves, a close third move was ignored, which could give a wrong "great move".
7. The live check had no limit on the months it loads. It has one. The endless loop in the finding could not happen for a player whose months are all loaded, because the condition ends there.
8. The browser test for older months passed without the button. Its player now needs the button.

## Round 2, on `bb93ec6`

All checks passed. Claude and Codex answered FAIL. Neither repeated a point of round 1. Fixed on 2026-12-11, with a failing test first:

1. Both: after reviews at both levels, asking for the older one did nothing visible. It is shown now and can be repeated.
2. Both: cards of games reviewed in the background, and of a cancelled waiting review, kept their old state.
3. Both: the analysis worker ended for good when the database could not be written, for example on a full disk. It now waits, notes the failure later and goes on.
4. Codex: a score limit for Black was labelled the wrong way round from White's side.
5. Codex: "Great" could rest on a second move whose score was only a limit.
6. Codex: the checks identified engines by process number, which macOS can reuse. A file lock held by the engine itself decides now.
7. Codex: a PGN that goes on after an automatic draw is accepted. This stays, because older rules and other sites do not end such games. They were reviewed only in part, which is fixed. See `docs/adr/0003-milestone-1-choices.md`.

The analysis version is now `pipeline_v2`, so reviews made with the old rules are not reused.

## Round 3, on `ad28fcc`

All checks passed. Codex answered FAIL. Claude's review did not run, because the provider was at its limit. Fixed on 2026-12-11, with a failing test first:

1. The test projects inherited `GIT_CONFIG`. This was the open point of milestone 0 and is fixed there.
2. A PGN that is marked as unfinished was accepted when its last move was mate. It is refused.
3. The error of one game was shown for the next one, and its retry started the wrong game.
4. The offline notice came back when the history was closed and opened again.
5. A client that already had every event of a finished review was kept waiting. It gets an answer that ends the stream.

## Added after round 3

The owner accepted a sidebar change for milestone 1 on 2026-12-11: the list switches between a player and imported PGNs, and can show one day. A first version of it was found in this folder. Before it was committed, these points were fixed with tests: a day of a running month showed old results, a month that began after the import looked empty, half-typed years gave an error, the list covered a game that was just imported on a phone, and a deleted player was still remembered.

The browser tests now choose a free port. Before, two runs at the same time could not start.

## Round 4, `998eab5`

Checks passed. Claude: PASS without findings. Codex: FAIL with five points.

| Point | Result |
|---|---|
| The played and the best move could be judged at different depths when the time limit ended a search | Fixed, `pipeline_v3`. In the stored Standard reviews this was so for 148 of 348 moves. Two real games reviewed again had none, in the same time. Earlier reviews keep their version and can be analyzed again |
| Many cancelled reviews could push out the events of a running one | Fixed. Only finished reviews are forgotten |
| A second, different result inside the move text was accepted | Fixed. A result followed by more moves is refused too |
| A test used a fixed process marker, so that two runs of the tests could stop each other | Fixed with a random marker |
| The browser tests read Playwright's cache in the home folder | Kept, see ADR 0003. The folder is readable only and holds no private data |

## Round 5, `4492097`

Checks passed. Claude: PASS without findings. Codex: FAIL with five points. All five fixed with tests that failed before:

| Point | Change |
|---|---|
| The second move of a gap could come from another depth | The gap only counts at one depth. Otherwise no Great |
| Losses of a move without one common depth still went into the average | They are left out, like the label |
| Several Result tags were not compared, and a tag inside a comment could count | Every tag of the header is compared. The header ends at the first line that is no tag |
| Many health requests at once could start several engines | One start at a time, and a failure is kept for a minute |
| The benchmark could read the memory of a process that took the number of a finished engine | Only engines that still hold their lock after the reading count |

## Round 6, `2c155f4`

Checks passed. Claude: PASS. Codex: FAIL with five points:

| Point | Decision |
|---|---|
| A PGN escape line starting with `%` ended the header scan, so a second Result tag went unseen | Fixed with a test. Escape lines belong to the header |
| A move word that python-chess reads only in part, such as `e4z`, passed when the word count fit | Fixed with a test. Every word has to be a whole move. All 314 games in the owner's data still pass |
| A game deleted while its review was asked for gave a 500 | Fixed with a test. It is reported as `GAME_NOT_FOUND` |
| The sandbox test listed the shared `/private/tmp` | Fixed on `m0/hardening`. It lists only a folder of the test |
| The benchmark may read the memory size of a process that took a finished engine's number | **Kept.** `ps -o rss` gives one number and nothing else about that process, and the reading is dropped when the lock shows the engine had ended. The owner runs the benchmark by hand, it is not part of the gate |

## Round 7, `cd4e931`

Checks passed. Both reviews failed. Points and decisions of 2026-12-13:

| Point | Decision |
|---|---|
| Claude and Codex: requests and the worker changed the event store at the same time. A finished review could be marked failed and lose its summary | Fixed with a test that reproduced the error. One lock guards every event |
| Codex: shutdown went through the cancel flags while the worker removed one | Fixed. Both happen under the same lock |
| Codex: `1. e4*` with a `1-0` tag passed, because the unfinished marker was written onto the move | Fixed with a test. A result written onto a move counts. All 314 games of the owner still pass |
| Codex: the live checks free a random port before the app takes it, and another copy of this app could take it in between | **Kept.** Proving the owner of the port needs `lsof`, which the sandbox of the gate does not allow, or a change to how the app starts only for a test. The window is a few milliseconds on a random high port. The owner's site uses port 8100 |


## Round 8, `df588d0`

All checks passed. Codex failed the review with six points. Held for the owner on 2026-12-13, then fixed on 2026-12-14
at the owner's word, each with a test that failed first. The analysis version is now `pipeline_v4`, so reviews made
with the old rules are not reused.

| Point | State |
|---|---|
| The job deadline was checked only when the engine sent output, so a silent engine held the worker until its 65-second watchdog | Fixed. A watcher asks the engine to stop as soon as the search is cancelled or out of time, and kills it after two more seconds |
| A comparison of the best and the played move could leave out a stronger third candidate, and the played move was then called Best with no loss | Fixed. The comparison now holds every candidate of the wide search with the played move, at one budget |
| Brilliant could rest on two plies of the acceptance line | Fixed. The line must be playable for four plies, unless the game ends sooner (section 5.4) |
| Brilliant applied the 95% cutoff to the best move's estimate, not to the position before the move | Fixed. The position before the move must be below 95%, and an unknown value refuses the label |
| When the snapshot of a running review could not be read, the review disappeared with its Cancel control | Fixed. The panel shows the error with Try again and keeps Cancel; Analyze is not offered |
| The average loss did not say how many moves it rests on (section 5.3) | Fixed. A row under it shows the moves counted out of the side's moves |

## Round 9, `32542f1`, 2026-12-14

All checks passed (`./lab test`: 166, 2 skipped; `sh scripts/verify-milestone 1`). Both reviews failed. This was the
one repair round the owner allowed, so the points are held for the owner and not repaired again:

| Point | By | State |
|---|---|---|
| `schemas/__init__.py:240`, `routes/__init__.py:115, 162`: `acplMoves` is required, so a review stored before it would answer 500 | Claude | Held. Not reproduced on the owner's data: all 11 completed reviews (pipeline v1 to v3) already hold `acplMoves`, and all 13 stored runs open with 200 |
| `engine.py:122-126`: the cancel watcher starts only after `analysis()` returns, so an engine that stalls on `isready` still holds the queue until the handshake times out | Codex | Held |
| `pipeline.py:181-189`: Great and Brilliant count as confirmed even when the time-limited confirmation did not reach a greater depth | Codex | Held |
| `pipeline.py:226-232`: Brilliant can rest on a bounded (upper-bound) score of the acceptance line | Codex | Held |
| `games.py:162-175, 194-207`: deleting a player while an archive download is in flight gives a 500 | Codex | Held |
| `BoardPanel.tsx:33-38, 102-111`: on a shown variation, captured pieces and material still follow the main line | Codex | Held |
