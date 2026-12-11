# Milestone 0 independent review

| | |
|---|---|
| **Verdict** | **FAIL. Do not approve M0 or start M1.** |
| Reviewed | `bootstrap/m0` at `e3da20ff9fd15fa518459e6fbdc217b330590b85`, baseline `0ce34ac` |
| Date | 2026-12-10 |
| Findings | 6 critical, 8 high, 8 medium |
| Environment | macOS (Darwin 25.6.0), Python 3.14.6 and 3.9.6, Git 2.50.1, codex-cli 0.175.0, Claude Code 2.1.341 |

The design is sound and small: a serial queue in SQLite, one worktree per attempt, agents that return edits without applying them, and fast-forward-only integration. The shipped tests pass. They miss the defects below because the scheduler tests replace `worker.py` and the worker tests replace `invoke()`, so no automated test runs the coordinator, worker and CLI layer together.

As delivered, the coordinator cannot complete the first M1 task, its Claude review often rejects correct code, and it cannot run in the background from the project's current location.

Requirements came from the owner's M0 brief to Codex, the owner's review brief, and spec sections 9, 11 and 12. The master spec does not define M0 (see M8).

## Results by area

| Area | Result | Basis |
|---|---|---|
| Claude and Codex orchestration | **FAIL** | Both directions complete with fake CLIs. Live: Claude implementing with Codex reviewing passed. Codex implementing with Claude reviewing failed on correct code (C2). |
| Scheduling and dependencies | PARTIAL | Order, dependencies and the single-runner lock work. The real plan cannot run (C1). A moved base halts a task for good (H4). |
| Branch and worktree isolation | PARTIAL | Separate worktrees, path scope, symlink and `.git` checks hold. Verification code is not isolated (C3). |
| Cross-agent review | **FAIL** | C2, H7 |
| Testing and repair loops | **FAIL** | Review and test feedback reaches the next attempt, with three attempts maximum. Three failure types can never be repaired (C6), and two loops have no limit (H1, H2). |
| Persistent checkpoints | PASS | Candidate, phase and feedback survive termination. Integration is idempotent. |
| Context and crash recovery | PARTIAL | Work resumes after SIGKILL and SIGTERM in both agent phases. Agents are orphaned (H3) and crash loops are unlimited (H2). |
| Quota-aware resume | **FAIL** | Works for recognised messages. Claude's session limit is not recognised (C4), and ordinary reviews can be mistaken for a limit (H1). |
| Human approval gates | **FAIL** | Typed confirmation works. Candidate test code can open the next milestone (C3), and the evidence is self-declared (H5). |
| Background execution | **FAIL** | The service works outside `~/Documents`. macOS blocks access to the current location (C5). |
| Security and credentials | PARTIAL | Provider keys are stripped, state is private (0700/0600), and no secrets are in the commit. Verification is unsandboxed (C3) and the secret filter has gaps (M1). |
| GitHub Actions | NOT VERIFIED | Never pushed or run (H8). `./lab test` passes 19/19 in a Linux container. |

## Critical

### C1. The first M1 task cannot pass
- **Where:** `automation/worker.py:217-220`, `docs/agent/tasks.json`
- **Problem:** verification runs in a fresh worktree, and nothing installs dependencies. `pytest` is not installed, and `node_modules` or a virtual environment in the main checkout does not exist in the worktree. Agents have no way to run an install, a generator or a test themselves.
- **Evidence:** the real `M1-CONTRACT` entry, with an ideal agent supplying a passing test, used all three attempts and blocked: `No module named pytest`.
- **Required:** add a defined, locked environment step per worktree before verification, and a way to produce lockfiles and generated files. Prove it with the real `M1-CONTRACT` verification command on a throwaway implementation.

### C2. Claude reviews without access to the code and rejects correct work
- **Where:** `automation/worker.py:62-63, 207-214`
- **Problem:** reviewer mode sets `--tools ''`, while the prompt asks Claude to review a commit and inspect its tests. With no tools, Claude sometimes writes imaginary commands and output, then rejects on that basis.
- **Evidence:** live trials on one correct candidate whose tests pass:

  | Reviewer tools | Accepted | Rejected |
  |---|---|---|
  | None (shipped) | 2 of 5 | 3 of 5: two invented command transcripts, one empty reply |
  | `Read,Glob,Grep` | 5 of 5 | 0 of 5 |

  In a separate live round trip, correct Codex code failed all three attempts. One rejection claimed `git show` and `cat` results, although no tool was available. This is a likely cause of the unexplained rejection in HANDOFF.md, whose text was not kept.
- **Also:** only the exact reply `PASS` is accepted. `PASS.`, `**PASS**` and `PASS` followed by a note each used all three attempts.
- **Required:** give the reviewer read-only tools, use a structured verdict, treat a malformed or empty reply as a reviewer error instead of a code defect, and keep the full rejection text in the private task directory.

### C3. Candidate test code can open the next milestone without the owner
- **Where:** `automation/worker.py:220`, `automation/control.py:139-157`
- **Problem:** verification runs agent-written code as the owner, with the real home directory, no sandbox, and write access to `.git/chess-lab/queue.sqlite`. The only gate is a value in that file.
- **Evidence:** a test file in the last M1 task changed the milestone. The coordinator then ran and integrated an M2 task. The journal shows no M1 approval. The same plan with an honest test stopped at the gate. Verification could also see `~/.codex/auth.json` (existence checked only, contents not read).
- **Context:** this needs a malicious or misled agent and a missed review. Live Claude did reject this sample in the one run tried. The brief makes the gate mandatory, so it should not depend on a reviewer noticing.
- **Required:** run verification in a sandbox with no access to coordinator state, credentials or the main `.git`. Check that an owner approval record exists before dispatching any milestone.

### C4. Claude's session limit is not recognised as a quota limit
- **Where:** `automation/worker.py:79-82`
- **Problem:** Claude Code 2.1.341 contains the message `You've hit your session limit`. The pattern matches `hit your limit` and `usage limit`, but not this.
- **Evidence:** a fake CLI returning that message with exit code 1 used three attempts within seconds and left the task `blocked`, which needs a typed owner retry. A real limit was not triggered.
- **Required:** match every limit message in the supported CLI versions, or preferably use structured output. Test with the exact strings. Parse the reset time: `retry_after` is read in `control.py:88` but never set, so every wait is one hour.

### C5. The background service cannot run from the current project location
- **Where:** `scripts/launch_agent.py:22-31`
- **Problem:** macOS privacy controls block launchd jobs from `~/Documents`, where this repository is.
- **Evidence:** a temporary launchd job using `/bin/sh`, the same interpreter as `lab`, got `Operation not permitted` when reading `lab` and when running Git there. The shipped plist worked for a project outside `~/Documents`. The shipped plist itself was not installed against the real checkout.
- **Required:** have `install` detect protected locations and refuse with instructions, or use a dedicated checkout elsewhere. Verify one real service tick as part of installation. Do not ask the owner to give a shell Full Disk Access.

### C6. Three failure types can never be repaired, even after an owner RETRY
- **Where:** `automation/worker.py:203-204, 220, 225-226`
- **Problem:** these errors leave the checkpoint at `review` or `verify`, so each attempt repeats the same failing candidate and the implementer is never called again.
- **Evidence:** after `RETRY`, with an agent that would now succeed, the implementer had still been called only once in the first case. The other two also stayed blocked with one implementer call.
  1. Diff over 200,000 bytes. A generated npm lockfile could plausibly exceed this.
  2. Verification leaves a file behind. This also happened in a live run on a fixture without `.gitignore`.
  3. Verification times out.
- **Required:** return to `implement` with feedback on each path, exclude or separately handle generated files in the size limit, and give the owner a command to discard a candidate.

## High

| ID | Problem and evidence | Required |
|---|---|---|
| **H1** | **A review that mentions rate limits is treated as a quota limit** (`worker.py:79-82`). `FAIL: the importer ignores HTTP 429 responses...` caused six reviews in six ticks with the attempt still at 1 and the finding lost. This would repeat hourly without limit. `M1-IMPORT` is about 429 handling, so this is likely. | Detect limits only from CLI errors or structured status, never from a successful reply. |
| **H2** | **Crash loops have no limit** (`control.py:79-100`). Eight hard crashes made eight agent calls, with the attempt still at 1 and nothing logged. At one service tick per minute this can drain quota. | Save a start count before each agent call and block after a limit. |
| **H3** | **Agents keep running after the coordinator dies** (`worker.py:28-38`). After SIGKILL and SIGTERM, in both phases, the first agent was still running while `resume` started another. | Handle SIGTERM by stopping the process group. Record the process group and clean it up on restart. |
| **H4** | **The coordinator stalls silently** (`control.py:69-83, 180-181`). A dirty checkout or a commit on the integration branch during a task makes every run exit 1, while `status` shows `ready` and `logs` shows nothing. The plist has no log paths. A moved base has no recovery command. | Record these errors, show them in `status`, and provide a safe rebase or restart of the task. |
| **H5** | **Gate evidence is self-declared** (`control.py:51-58`, `docs/agent/m0-verified.json`). Approval succeeded after `worker.py` was replaced with a stub and its tests deleted. The file is hand-written, names no reviewed commit, and cites a fixture commit that is not in this repository. M1 approval also succeeded with an unreviewed commit on top. | Generate evidence from a real run, bind it to the commit, require a passing independent review of that commit, and reject approval if the code has changed. |
| **H6** | **Implementation errors are not explained to the agent** (`worker.py:183-194`). JSON in a code fence and out-of-scope edits each failed three times, and the retry prompts had no feedback. | Save the error as feedback. Accept a single fenced JSON block or use schema output. |
| **H7** | **The reviewer never sees test results** (`worker.py:206-220`). Review happens before verification, although AGENTS.md says the reviewer checks acceptance evidence. | Verify first, then give the reviewer the command, result and output. |
| **H8** | **Required delivery and test coverage are incomplete.** The branch is not on GitHub and CI has never run. `invoke()`, `preflight.py` and service installation have no automated tests, and no test joins the coordinator and worker. | Publish, get a green run on both systems, and add end-to-end tests with fake CLIs. |

## Medium

| ID | Problem | Required |
|---|---|---|
| **M1** | The secret filter accepted `github_pat_`, AWS, Google, Slack and npm token formats, a database URL with a password, and files such as `secrets.json`, `.pypirc` and `id_ecdsa`. | Use a maintained scanner, or extend and test the list. |
| **M2** | `start` after `stop` exits 0 and does nothing. | Resume, or fail with a clear message. |
| **M3** | The first command run, including `status`, fixes the integration branch permanently. Running it on the wrong branch makes approval impossible, with no command to change it. It also ties M1 to `bootstrap/m0`, unlike the branches in spec 12.2. | Set the branch explicitly in `setup` and allow an owner change at a gate. |
| **M4** | QA tasks may edit the coordinator's own tests, `scripts/launch_agent.py` and CI. `M1-CONTRACT` may also edit `scripts/launch_agent.py`. | Protect these paths. |
| **M5** | Task status, evidence and commit are not written to the ledger, and no handoff is produced per task (spec 12.2). Records exist only in local `.git`. | Export status, handoffs and approvals. |
| **M6** | Worktrees are never removed. Two successful tasks left four. | Clean up after integration and keep failed ones for diagnosis. |
| **M7** | A command issued while the coordinator is running fails with `[Errno 35] Resource temporarily unavailable`. | Say that the coordinator is already running. |
| **M8** | M0 requirements are not in the repository. | Commit the owner's M0 objectives and acceptance criteria. |

## Failure scenarios to plan for

1. **Overnight run:** Claude's session limit is reached, the task blocks within seconds, and nothing resumes until the owner types a retry (C4).
2. **Service installed today:** launchd cannot read the project, and neither `status` nor `logs` says so (C5, H4).
3. **M1-IMPORT review:** Claude correctly reports missing 429 handling, and the coordinator waits and repeats the review every hour (H1).
4. **Frontend task:** a lockfile pushes the diff over the limit, and no command recovers the task (C6).
5. **Owner commits a note during a task:** the task stops permanently (H4).

## What works

- `./lab test`: 19/19 on macOS with Python 3.14.6 and 3.9.6, and on Linux with Python 3.12.16.
- Without typed approval, `start`, `resume` and `service` did not cross a gate. Wrong text, the wrong milestone and non-terminal input are refused.
- Recognised quota limits wait 60 minutes, then resume on the same attempt. A limit during review keeps the candidate.
- A crash between the Git fast-forward and the database update recovers without duplicate work.
- `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `ANTHROPIC_BASE_URL` do not reach child processes.
- HANDOFF.md is accurate that the service was not installed and real quota exhaustion was only simulated. Codex's final message was accurate that the push was blocked.

## Not verified

- Hosted GitHub Actions, because the branch is not published.
- A real provider limit, to avoid using up the owner's subscriptions.
- Sleep, reboot and logout with the service installed.
- The actual M1 tasks, which are out of scope.

The live sample is small: 5 reviews per configuration, plus four worker round trips or review calls. It shows that the C2 problem is real, not its exact rate.

## Conditions for a PASS

1. Fix C1 to C6 and H1 to H8, each with a regression test that fails on `e3da20f`.
2. Add end-to-end tests that use the real coordinator and worker with fake CLIs.
3. Run the live round trip in both directions on a code task, with at least five consecutive correct Claude verdicts on good code and one correct rejection of bad code.
4. Show one real service tick from the location where the project will run.
5. Show a green CI run for the exact commit under review.
6. Fix the medium findings or record an owner-accepted reason for each.

Keep M0 gated and do not start M1 meanwhile. Run the review again on the new commit.

## Reproduce

```bash
python3 docs/agent/reviews/m0-probes/probes.py
```

This takes about two minutes, contacts no provider, and prints observed behaviour without asserting results. It leaves `m0probe-*` directories in the system temp folder and is separate from `./lab test`. Live CLI, launchd and container checks were run separately and are not included.
