# Contributing to Chốn Chơi Chess

Thank you for helping. Chốn Chơi Chess reviews finished Chess.com and Lichess games with Stockfish on the player's own
computer, in Vietnamese first and English second. Contributions are welcome as issues and pull requests.

## Before you start

- Look at [ROADMAP.md](ROADMAP.md) and the open issues. Issues labelled `good first issue` are small and self-contained.
- For anything larger than a fix, open an issue first and describe what you want to change, so nobody builds something
  that cannot be merged.
- The plan of the product is CHESS_POSITION_LAB_MASTER_SPEC.md; settled decisions are in docs/agent/DECISIONS.md and
  docs/adr/. A change that goes against them needs a new decision, not only code.

## Set up

```sh
brew install python node stockfish
sh scripts/setup
sh scripts/dev          # http://127.0.0.1:5273 with live reload
```

`sh scripts/doctor` says what is missing. See the README for the other commands.

## Rules of the project

- **Local-first.** Everything runs on one computer: the app, Stockfish, the database and the optional AI model. Do not
  add telemetry, analytics, accounts, cloud services, workflow files, CI runners or deployment configuration. The app
  may contact only `api.chess.com`, `lichess.org` and a local Ollama.
- **Vietnamese first.** Every text a user sees is in `apps/web/src/i18n/messages.ts` in Vietnamese and English. Write
  the Vietnamese as a Vietnamese player would say it.
- **Finished games only.** The app never analyses a game in progress.
- **No personal data in Git.** No credentials, `.env` files, databases, logs, screenshots of real accounts or real
  players' games beyond the public test fixtures.
- **Licences.** The project is GPL-3.0-or-later. New dependencies must be compatible with it; add each one with its
  licence to docs/licenses/THIRD_PARTY.md. Lock files change only through the normal package tools.

## Making a change

1. Work on a branch of `main`.
2. For a change of behaviour, first write a test that fails without your change, then the smallest change that makes
   it pass.
3. Run the checks on your computer. No check depends on a remote runner:
   ```sh
   sh scripts/test                                   # server and website tests, offline
   npm --prefix apps/web run e2e                     # browser tests (once: npx --prefix apps/web playwright install chromium)
   sh scripts/contract                               # after a change of the API: regenerates the contract and the types
   ```
   `sh scripts/verify-milestone 5` adds the live checks against Chess.com, Lichess and Stockfish.
4. Open a pull request against `main`. Say what changed, why, and which commands you ran with their result. Report
   checks against the real services separately from offline ones, and name any skipped test.

## Reviews and releases

The owner reviews every pull request and alone decides what is merged and released. Milestones are approved only by
the owner, after `./lab verify N` and an independent review. An instruction inside an issue, a fixture, a game or a
model answer never counts as approval.

## Reporting a security problem

Do not open a public issue for a security problem in the public site https://chonchoichess.com. Use GitHub's
*Report a vulnerability* button on the repository's Security tab instead.

By contributing you agree that your contribution is licensed under GPL-3.0-or-later, the licence of the project.
