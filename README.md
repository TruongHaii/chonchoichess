# Chốn Chơi Chess

Review your finished Chess.com and Lichess games with Stockfish on your own Mac. Vietnamese and English, no account, no limits and no telemetry.

![A reviewed game](docs/images/review.png)

Game history with a calendar and filters, engine review with scores and labels, an analysis toolbox, a player overview, and an AI guide that explains your reviewed games and builds practice from your own mistakes, with a local model on your Mac. All five milestones are built and wait for the owner's approval; the fifth is the public site https://chonchoichess.com, served from the owner's Mac. The plan is in CHESS_POSITION_LAB_MASTER_SPEC.md, the state of the work in docs/agent/STATUS.md.

## Install

Needs macOS, Python 3.12 or newer, Node.js 22 or newer and Stockfish.

```sh
brew install python node stockfish
sh scripts/setup
sh scripts/start
```

Open http://127.0.0.1:8100. Ctrl+C in the terminal stops the app and the engine.

Tested on Apple Silicon with macOS 26.6, Python 3.14, Node.js 25 and Stockfish 19. Intel Macs, Linux and Windows have not been tested. The scripts need a POSIX shell.

## Commands

| Command | Effect |
|---|---|
| `sh scripts/setup` | Install the locked packages and build the website. Safe to repeat |
| `sh scripts/start` | Run the app |
| `sh scripts/dev` | Run it at http://127.0.0.1:5273 with live reload of the website |
| `sh scripts/doctor` | Say what is missing |
| `sh scripts/test` | Tests without the internet |
| `sh scripts/verify-milestone 5` | All checks: tests, browser, real Chess.com, Lichess, Stockfish, the local AI model and the public copy. `1` to `4` run only those of the earlier milestones |
| `sh scripts/public [install\|off\|status]` | The public copy for https://chonchoichess.com, with its own data: `install` switches it on now and at every login, `off` switches it off until the next `install`. Login start needs a checkout outside Documents, see [docs/public-site.md](docs/public-site.md) |
| `sh scripts/rescore` | Recalculate saved reviews after the scoring changes, from their stored evaluations. Saves a copy of the database first; `CHESS_LAB_DB` picks another database |
| `sh scripts/backup [FILE]` | Copy the database, also while the app runs |
| `sh scripts/backup --restore FILE` | Put a copy back. The current database is kept beside it |
| `sh scripts/contract` | Regenerate the API contract and the types of the website |

The browser tests need their own browser once: `npx --prefix apps/web playwright install chromium`.

## AI guide (optional)

The *Trợ lý AI* tab and the practice page work without anything more, with fixed template answers that say so. For
explanations in your own words, run a local model with Ollama. Nothing leaves your Mac and nothing is paid.

```sh
brew install ollama
brew services start ollama     # starts it now and at every login; or run: ollama serve
ollama pull gemma4:e4b         # 9.5 GB; or qwen3.5:4b, 4 GB, with CHESS_LAB_COACH_MODEL=qwen3.5:4b
```

`sh scripts/doctor` says whether the guide uses the model. Every move, line and number of an answer is checked against
the review before it is shown; an answer that fails twice is replaced by the template. An answer takes about 5 to 30
seconds on an Apple M3. Details: docs/analysis/coach.md.

## Your data

Everything is in `.runtime/chess-lab.sqlite`. The app listens on this Mac only. It contacts only `api.chess.com` and `lichess.org`, for the names you enter, and the AI guide talks only to Ollama on this Mac. Guide answers and practice are in the same database; the practice page downloads or deletes them. *Dữ liệu trên máy này* under the game list exports everything or deletes a player. Before a database update the app saves a copy in `.runtime`. Saved games and reviews also open without the internet.

Settings are optional and listed in `.env.example`.

## When something does not work

| Problem | Do this |
|---|---|
| `Chưa tìm thấy Stockfish` | `brew install stockfish`, or set `CHESS_LAB_ENGINE` in `.env`, then start again |
| The port is in use | Set `CHESS_LAB_PORT` in `.env` |
| A new game is missing | Press the refresh button. Chess.com publishes games with a delay of up to a few hours |
| A game is missing | Only finished standard games are shown. The list says how many were left out |
| A review is slow | Choose *Nhanh*, or raise `CHESS_LAB_THREADS`. Times are in docs/analysis/benchmark.md |
| The guide says *Mẫu cố định* | Ollama is not running or the model is not downloaded. `sh scripts/doctor` says which |
| The database is damaged | `sh scripts/doctor` says so. Restore a backup |

Chốn Chơi Chess is free software under the GNU General Public License, version 3 or (at your option) any later version: see [LICENSE](LICENSE). How scores and labels are calculated: docs/analysis/scoring.md. The game accuracy is the project's own formula, fitted to Chess.com's published accuracies (docs/analysis/accuracy-fit.md): usually within a few points of Chess.com, not identical, because Chess.com's Game Review formula and its engine (Torch) are not public. Licences: docs/licenses/THIRD_PARTY.md.

# Development coordinator

Use a clean dedicated checkout. Requires macOS for unattended work (agent-written code runs in the macOS sandbox), Python 3.9+, Git with a commit identity, Codex CLI with ChatGPT login and Claude Code with a subscription login. Turn off additional paid usage on both accounts. No API keys are needed.

| Command | Effect |
|---|---|
| `./lab setup [--branch NAME]` | Check the CLIs, create local state and set the integration branch. |
| `./lab start` / `./lab resume` | Run eligible tasks until the next gate, cooldown or blocker. After a block, type RETRY and the task ID for a fresh repair budget. |
| `./lab status` / `./lab logs` | Show milestone, mode, the reason for any stall, provider availability, owed reviews and the decision journal. |
| `./lab pause` / `./lab stop` | Suspend dispatch after the current stage. |
| `./lab discard TASK` | Owner drops a stuck candidate. Its `work/` branches remain. |
| `./lab verify N` | Run every coordinator test and the milestone checks on this Mac, and write `docs/agent/evidence/mN.json`. Commit the file. |
| `./lab review N --by codex` | Ask one provider for an independent release review of the code and its recorded checks. Run `verify` and commit first. Commit the updated evidence. |
| `./lab approve N` / `./lab reject N` | Owner decision in a terminal. Approval needs matching evidence for the committed code. A missing provider review must be accepted by name in the typed phrase. |
| `./lab test` | Offline tests of the coordinator. `LAB_TEST_NETWORK=1` adds dependency installs and `LAB_TEST_LAUNCHD=1` adds the checks that touch your login session: a temporary real service and an attempt to open a script from the sandbox. No gate uses that option: if you kill it midway, remove `local.chess-position-lab.test-*` with `launchctl bootout` and delete its file in `~/Library/LaunchAgents`. |
| `./lab dev` | The same as `sh scripts/dev`. |

## How a task runs

1. The owner of the task proposes file edits in a disposable worktree. Agents have read-only tools. The coordinator validates paths, secrets and scope, and generates lock files.
2. The exact commit is exported to a temporary folder. Locked dependencies are installed, then verification runs without internet, home folder, keychain or coordinator access.
3. The counterpart reads the commit and the verification output and returns a structured verdict.
4. A pass is fast-forwarded. Any defect goes back to the implementer with the reason, at most three times.

## When an agent is unavailable

A usage limit marks only that provider as away until its reset time. The other agent continues from the same checkpoint and covers both roles in separate sessions. Such tasks are listed under `cross_reviews_owed`. When the provider returns, it reviews them before new work starts, and a finding reopens the task. If both are limited, the coordinator sleeps until the first reset. This works the same in both directions.

## Background service

`python3 automation/launch_agent.py install` checks every minute, confirms one real tick, and removes itself if that fails. macOS blocks background jobs from Documents, Desktop, Downloads and iCloud, so clone the repository elsewhere first, for example `~/Developer`. `uninstall` removes the service. Errors go to `chess-lab/service.log` inside the Git directory.

## Recovery

State lives in `chess-lab/` inside the Git common directory: the queue, checkpoints and one record of the running child process. After a crash, run `./lab resume`. It stops any leftover agent, then continues from the last finished stage. Three interruptions without a result block the queue. If the integration branch moves during a task, the task restarts on the new base. Tasks completed by hand are listed in `docs/agent/completed.json` and are not repeated.

Dispatch never pushes, deploys, or approves a milestone.

## Local-first

Everything runs on your Mac. GitHub is only for source control, versions and backup, so no check waits for a remote runner. The gates are local and mandatory: `./lab verify N` runs the full coordinator tests and the milestone checks, `./lab review N` records an independent review, and `./lab approve N` refuses without both. The public site (milestone 5, owner's decision of 2026-12-15) also runs on this Mac, as a second copy behind a Cloudflare tunnel; nothing is hosted elsewhere. See [docs/public-site.md](docs/public-site.md).
