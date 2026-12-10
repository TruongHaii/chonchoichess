# Milestone 0 review log

The first review is in `M0-REVIEW.md`. Later rounds reviewed the whole coordinator in a fresh read-only Claude session. Reviewers cannot run commands, so each finding was checked by the implementer before it was fixed.

| Round | Revision | Verdict | Subject of the findings |
|---|---|---|---|
| 1 | `52c057d` | FAIL, 9 | Unsandboxed milestone checks, unbounded owed reviews, lost dependency errors, lock bypass by case |
| 2 | `5244b06` | FAIL, 9 | Evidence bound to the wrong revision, loose verdict checks, writable shared cache, linked lock file |
| 3 | `a68d0cd` | FAIL, 5 | launchd and local sockets reachable, detached daemons, stale live results, approval race |
| 4 | `aa8645c` | FAIL, 3 | Owner preferences, fast detached children, Codex reads outside its checkout |
| 5 | `0081330` | FAIL, 6 | Environment of other processes, owner terminals, unfinished checks, unregistered children |
| 6 | `6deba13` | FAIL, 6 | npm shrinkwrap, lock timeouts, hidden wrong verdicts, stale worktrees and owed reviews |
| 7 | `cd4115e` | FAIL, 3 | Folders replaced by links, links above a lock file |
| 8 | `f1c6d54` | FAIL, 4 | Three minor: half-made setup, service tick behind a running coordinator, unredacted journal. One refuted, below |
| 9 | `70eab23` | FAIL, 3 | launchd test forced into every gate, reaping by group ID alone, text cut before redaction |
| 9, Codex | `70eab23` | No result | Codex read nothing: the prompt forbade all commands, and Codex reads through its shell. Prompt fixed |
| 10 | `2d30a95` | FAIL, 2 | Findings forgotten after refused edits or a moved branch |
| 10, Codex | `2d30a95` | FAIL, 10 | Tests touching real preferences, launchd and Git variables, owed reviews dropped at approval, work off the approved revision, requirements missing from the evidence |
| 11 | `7603488` | FAIL, 4 | Gate ignored reopened earlier tasks, owed reviews after M4, findings lost after failed tests or a discard |
| 11, Codex | `7603488` | FAIL, 7 | Git hooks, incomplete digest and evidence rows, keys passed to preflight, gate ignoring reopened tasks, two tests touching owner state |
| 12 | `315fb5b` | PASS | None |
| 12, Codex | `315fb5b` | FAIL, 9 | Evidence rows not checked one by one, checks run from an editable checkout, restored evidence, raw diagnostics, Node directly under home, reused PID in the watcher, login flag |
| 13 | `11acb04` | PASS | None |
| 13, Codex | `11acb04` | FAIL, 6 | Owed review before the merge, printed text imitating a result, reviews without verified checks, two probes of the owner's session, owner Git settings in fixtures |

## Refuted

Round 8 suspected that sandboxed code could hard-link or clone a hidden file into its own folder, because `file-link` and `file-clone` are not named in the profile. It marked this as unconfirmed. On macOS (Darwin 25.6.0) `link`, `clonefile`, `copyfile` with `COPYFILE_CLONE`, `rename` and `renamex_np` with `RENAME_SWAP` are all refused, with and without internet access. `test_hidden_files_cannot_be_linked_cloned_or_swapped_in` repeats this.

## Accepted

`test_real_service_completes_a_task_and_uninstalls` loads a real job into the owner's login session, and killing it midway can leave that job behind (round 9, Codex rounds 10 to 12). It is the only check of a real launchd service. No gate runs it, it needs `LAB_TEST_LAUNCHD=1` typed by the owner, its label is random, and the README says how to remove a leftover.
