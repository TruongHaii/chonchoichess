# 0006 AI guide of milestone 4

Accepted on 2026-12-14 for `m4/integration`. The owner started milestone 4 before accepting milestones 1 to 3, with a
local model through Ollama installed by Homebrew.

| Choice | Reason |
|---|---|
| One provider: a local Ollama server on this Mac. No remote provider exists in the code, so there is nothing to enable or consent to, and no key | Section 8.2 allows a local default and asks for remote processing only by choice. Local-first and no API billing (CLAUDE.md) |
| Only `http` on `127.0.0.1`, `localhost` or `[::1]`, no redirects | A setting cannot turn the guide into a client of another server (SSRF, section 9) |
| Template answers when no model is configured, the model is missing or not running, and after a failed answer. The page names which | Section 8.2: never pretend AI is connected |
| The evidence packet is built by the server from the selected game, its completed review and the selected half-move. The model never chooses a game, review or player | Section 8.3. A message for another player or review is refused before anything is asked |
| The output format is built per question: evidence ids and verified line ids are the only allowed values, and a board arrow names its record, whose move the server draws | Small local models wrote words and guessed squares where squares belong. Constrained output removes those failures without trusting the model; the validator still checks everything |
| One repair with the list of problems, then the template | Section 8.4: bounded repair, no loop |
| Up to three moves named in a question are searched by Stockfish before the model is asked | Section 8.1: a hypothetical move is verified before any claim, or labelled not checked |
| One question at a time in its own queue, cancellable at any moment, with a time, output and context limit | A local model can take a minute on this Mac and must not block reviews |
| Prompts and answers are stored in the database for history and export, never written to logs | Section 9: no raw prompts or answers in logs |
| Practice positions come only from the player's own reviewed mistakes with a stored best line. Another move counts only after Stockfish checks it now | Section 8.1 and 8.5: accept equally good moves after verification, never leak the answer |
| The study plan is arithmetic over completed reviews and names recurring weaknesses only from five reviewed games | Section 8.1: say when the sample is limited, no invented history, no rating promise |
| Migration 0004 adds `coach_thread`, `coach_message`, `training_item` and `training_attempt`, deleted with their game, player or review | Nothing of milestones 1 to 3 changes |

## Default model

`gemma4:e4b` (Apache-2.0, 9.5 GB). Chosen on the owner's Mac from `qwen3:4b`, `qwen3.5:4b`, `qwen3.5:9b` and `gemma4:e4b`
by the share of answers that pass the validator in both languages, by how closely the valid answers keep to their
records, and by time. `qwen3.5:4b` is the lighter choice. Measurements: `docs/analysis/coach-rubric.md`. Any
installed Ollama model can be set with `CHESS_LAB_COACH_MODEL`.
