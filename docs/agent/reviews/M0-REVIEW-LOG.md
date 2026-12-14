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
| 14, Codex | `ac56899` | FAIL, 6 | Preliminary read. Checks sharing one checkout, failure marker per milestone, reviews of invalid rows, wide process listing, probes of the owner's session |
| 15, Codex | `f56a53b` | FAIL, 6 | Preliminary read. Logged-out agent not covered, endless late rejections, restored evidence hiding a failed review, wide folder scan, test traffic to a public address, signing in the launchd fixture |
| 16, Codex | `7bf8ac3` | FAIL, 7 | Preliminary read. Verdict recorded for a moved HEAD, missing CLI not covered, self-review counted as a live round trip, live fixture on Python 3.11 and 3.12, linked browser cache, raw PID in a test cleanup, TCP probe |
| 17 | `993a84c` | PASS | Official. Saw the recorded checks: 128 tests (2 opt-in skipped) and all four live checks passed |
| 17, Codex | `993a84c` | FAIL, 5 | Official. Browser cache linked to a private folder, login probe outside the crash record, release commands ignoring a recorded limit, older PASS blocking a newer exception, one error counter for all owed reviews |
| 18 | `d77b2f7` | PASS | Official. Saw the recorded checks: 131 tests (2 opt-in skipped) and all four live checks passed |
| 18, Codex | `d77b2f7` | FAIL, 5 | Official. Crash between saving and recording a late rejection, loose marker match, test using the owner's folders, deleted or respelled manifest keeping its lock, unbounded integration failures |
| 19 | `ec10fc2` | PASS | Official. Saw the recorded checks: 133 tests (2 opt-in skipped) and all four live checks passed |
| 19, Codex | `ec10fc2` | FAIL, 4 | Official. No new approval after a repair of the approved last milestone, installer removing a job it did not start, Git template folder in fixtures, folder scan (accepted below) |
| 20 | `94dd07f` | none | Official checks passed: 136 tests (2 opt-in skipped) and all four live checks. Claude reached its limit, so it gave no verdict |
| 20, Codex | `94dd07f` | FAIL, 6 | Official. Open, listed below |

## Refuted

Round 8 suspected that sandboxed code could hard-link or clone a hidden file into its own folder, because `file-link` and `file-clone` are not named in the profile. It marked this as unconfirmed. On macOS (Darwin 25.6.0) `link`, `clonefile`, `copyfile` with `COPYFILE_CLONE`, `rename` and `renamex_np` with `RENAME_SWAP` are all refused, with and without internet access. `test_hidden_files_cannot_be_linked_cloned_or_swapped_in` repeats this.

## Accepted

`test_real_service_completes_a_task_and_uninstalls` loads a real job into the owner's login session, and killing it midway can leave that job behind (round 9, Codex rounds 10 to 12). It is the only check of a real launchd service. No gate runs it, it needs `LAB_TEST_LAUNCHD=1` typed by the owner, its label is random, and the README says how to remove a leftover.

`test_launch_services_cannot_start_anything_outside` asks the real LaunchServices to open a script from inside the sandbox (Codex rounds 13 and 14). If confinement broke, Terminal would run a script that only creates a file in a temporary folder. It is the only check that the rule works and not just that it is present. No gate runs it, and it needs the same `LAB_TEST_LAUNCHD=1` typed by the owner. The profile rules themselves are checked in every run.

`processes.marked` reads the command line and environment of this user's processes that started after the run did, and keeps only matching PIDs in memory (Codex round 14). Without it, a child that detaches between two samples keeps running. Nothing read is stored, printed or sent.

`processes.kill_inside` asks `lsof` for the working directory of this user's processes that are younger than the disposable folder (Codex rounds 15 and 19). Which processes sit in a folder cannot be found without looking at their working directories. It covers macOS system binaries, whose environment `marked` cannot read. Only processes inside the disposable folder are stopped, and nothing read is stored, printed or sent.

## Findings of round 20, fixed on 2026-12-11

On 2026-12-11 the owner allowed Milestone 1 to start without Codex's pass on Milestone 0. The gate of Milestone 0 is separate from that: it stays closed while Codex's last verdict on the current code is a FAIL. As everywhere, only a verdict that is missing can be accepted by the owner, by name. Each finding has a test that failed before its fix:

1. A release review read HEAD twice. It now reads it once, and evidence, checks and the verdict all belong to that commit.
2. A commit by the owner after a crash between merge and record made an integrated candidate look dropped. A verified candidate that is in the branch now counts as integrated, and its owed review stays.
3. A manual completion record hid a reopened task. A late rejection now remembers the commit it was made on, and only a newer completion counts. Discarding the task keeps this.
4. The installer's cleanup could remove a job of another installer. After a failed load it now removes only its own file, which it creates exclusively.
5. The installer accepted any tick. The service now reports a random value that only its own installation knows.
6. Milestone evidence kept the end of the script's output. It now keeps only counts of passed, failed and skipped tests.

## Round 21, on `4e3efc5`

All checks passed and Claude's review passed. Codex confirmed the fixes of round 20 and found four points, all fixed on 2026-12-11:

1. This log said the gate needs both reviews, while a missing one can be accepted by name. The rule is intended and tested. The wording above was wrong.
2. A PASS removed the rejection marker before it was stored. A refused store now leaves the rejection in place.
3. `GIT_CONFIG_PARAMETERS` from a Git alias could override the hook protection. The coordinator and the tests now drop it.
4. Two process tests used `/` as their folder. They use temporary folders now.

## Round 22, on `6f15aa0`

All checks passed and Claude's review passed. Codex found four points, all confirmed with a failing test and fixed on 2026-12-11:

1. `pause` and `stop` let a task run through verification and review. They now take effect after the running stage, and no budget is spent.
2. After the owner typed the approval, only the commit and the files were checked again. Now the whole gate is, including the branch.
3. A hard kill during verification left the sandbox folder and possibly a detached process. The folder is recorded before it is created, and the next run removes both.
4. Some tests left temporary folders. All of them now clean up.

## Round 23, on `925b95f`

All checks passed and Claude's review passed. Codex found four points. The owner asked on 2026-12-11 to fix them and to run one more round. All were confirmed with a failing test:

1. The test projects inherited `GIT_CONFIG` and wrote to the file it names. Every `GIT_` variable is dropped now, except the identity and the choice of the usual settings files.
2. A hard kill during the live check could leave a subscription CLI running. Runs inside a run now carry both markers, so the next start finds them. The fixtures of this check are in a recorded folder, which is removed too.
3. A sandbox folder that could not be removed was forgotten. Cleanup now takes back permissions and locks first. If the folder still stays, the check fails, its record is kept and the next run tries again.
4. One test cleaned up before it looked. It now checks the process group, the marker and the working folder one by one. A detached macOS system program that ends up outside a very short run is found by its folder only, because macOS hides its environment.

## Round 24, on `9a5b9be`

All checks passed, the four live checks included, and Claude's review passed. Codex found four points:

1. The nested-process test used a fixed marker and `/tmp`. It now uses a random marker and its own folder.
2. A marker among the arguments of an unrelated process counted like one in its environment. Only the environment counts now, with a test.
3. Code under test can connect to services that already listen on this Mac's loopback addresses. **Kept as a known limit.** Tests need loopback for the servers they start, and the macOS sandbox cannot tell a port the code opened from one it found. The owner's services on this Mac should not trust a connection only because it is local.
4. Code under test could read files that other programs leave in shared temporary folders. `/private/tmp`, `/private/var/tmp`, `/private/var/folders`, `/Users/Shared` and `/Volumes` are now closed, except for the folder of the run. The coordinator tests and the full milestone 1 check, with Chromium, pass inside the closed sandbox.

## Round 25, on `de0c5b4`

All checks passed, the four live checks included, and Claude's review passed. Codex found three points, all confirmed with a failing test and fixed on 2026-12-13:

1. A release review that answered did not clear its provider's count of limits, so limits days apart could still block the coordinator. An answer now clears it, as for tasks.
2. An installer that timed out removed the job by its label, even when the owner had meanwhile installed another one. It now removes only the file it wrote itself.
3. A skipped test with a docstring was named by its description. The name is now taken from the line before.

The sandbox test that listed `/private/tmp`, found in the milestone 1 round, now lists only a folder of the test.

## Round 26, on `3316f0f`

All checks passed, the four live checks included. Both reviews failed. All points confirmed with a failing test and fixed on 2026-12-13:

1. Claude: since the shared temporary folders are closed, the decoys of the tests for the home folder and the coordinator state were closed by that rule alone. Removing the home or hidden rule would have gone unnoticed. A new test closes them with the shared rule switched off, and it fails when the home and hidden entries are removed.
2. Codex: the installer checked its own file only before removing the job. It now checks right before and after, and keeps a file that another installation wrote. launchd knows jobs by label only, so a replacement in the moment between the check and the removal remains possible.
3. Codex: live checks that answered did not clear the count of limits. They do now.


## Round 27, on `4c6041c`

All checks passed, the live provider checks included. Codex failed the review with three points; Claude's review
stopped at its usage limit. Held for the owner on 2026-12-13, then fixed on 2026-12-14 at the owner's word, each with a
failing test first:

1. `automation/control.py:404`: live checks cleared a provider's limit strikes only when they passed. A provider that
   answered with a wrong verdict kept its strikes, so its next limit could block the scheduler. The live check now
   records `answered` on a failed check that got an answer, and the gate clears strikes on it. A failure without an
   answer (a broken fixture, a crash) still keeps them.
2. `tests/automation/test_units.py:84`: the symlink test pointed into the shared `/tmp`. It now points into a folder
   the test owns and checks that nothing was written there.
3. `tests/automation/test_units.py:256`: the denied-programs test took its list from `sandbox.BLOCKED`, the same list
   that writes the rule. The list is now written out in the test, so dropping a program from the rule fails it.

## Round 28, on `876d951`, 2026-12-14

All checks passed (`./lab test`: 166, 2 skipped; the four live provider checks passed). Both reviews failed. This was
the one repair round the owner allowed, so the points are held for the owner and not repaired again:

| Point | By | State |
|---|---|---|
| `live_smoke.py:70-78, 104-106`: `implement()` counts every `RuntimeError`, `ProviderError` included, as a used attempt, so a provider that never answered (exit code, answer outside the schema, a fixture error) is recorded `answered` and its strikes are cleared. The round 27 test mocks the `False` return and misses this path | Claude and Codex | Held |
| `live_smoke.py:88-109`, `control.py:399-406`: a provider that gives a valid review verdict and then meets its limit on the next fixture is recorded only with the limit, so the limit is added to the old series of strikes | Codex | Held |
| `evidence.py:35-41`: evidence is rewritten in place; a kill during the write can leave truncated JSON that the next `./lab verify N` cannot read | Codex | Held |
