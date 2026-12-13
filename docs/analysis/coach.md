# AI guide (milestone 4)

The guide explains completed, reviewed games. It is a tutor after the game, never an engine of its own and never help
during a game. Every concrete thing it says comes from stored records and is checked before it is shown.

## How an answer is made

1. **Evidence packet** (`apps/api/app/coach/context.py`). Only stored records of the selected game, its completed
   review and, for a plan, the player's own reviewed games. Each fact has an id (`ply50:played`, `ply50:best`,
   `ply50:cand2`, `ply50:tactics`, `game:white`, `plan:weakness1` …). Lines have ids (`pv:ply50:best`) and are exact
   engine lines, replayed from their position and cut at the first illegal move. A game review sends phase figures and
   at most five turning points, never the PGN. Names, headers and comments are not instructions: PGN comments are not
   in the packet at all, and names are plain values.
2. **Checked moves.** When a question names a legal move that the review did not evaluate, up to three such moves are
   searched by Stockfish (depth 16, 3 s each) *before* the model is asked, and enter the packet as `ply50:try1` with
   their line. Without Stockfish they are reported as not checked.
3. **Model** (`provider.py`). A local Ollama server only: `http://127.0.0.1`, `localhost` or `[::1]`, no redirects, no
   remote provider, no API key. The answer is forced into the JSON schema of section 8.4 (`format`), built for each
   question so that only its own evidence ids and the lines of the selected position can be written, and a board arrow
   names a record whose move the server draws. The packet explains from whose side its figures are. Also
   `think: false`, temperature 0.2, an output limit, a context limit and a time limit. A watcher closes the connection
   on cancel or timeout, also before the first word. Prompts and answers are never logged.
4. **Validator** (`validate.py`). Problem codes:

   | Code | Means |
   |---|---|
   | `INVALID_JSON`, `SCHEMA` | not the declared shape, extra fields, a claim without evidence |
   | `UNKNOWN_EVIDENCE` | an id that is not in this packet (also every id of another game or review) |
   | `UNKNOWN_MOVE` | a move written in the text that no record holds |
   | `UNKNOWN_LINE`, `LINE_MISMATCH`, `ILLEGAL_MOVE`, `WRONG_POSITION` | a recommendation that is not the first move of a verified line of this position |
   | `NUMBER_MISMATCH` | a number in a claim that the cited records do not hold (44.7 may be written 44,7 or 45) |
   | `UNSUPPORTED_MATE` | mate claimed where no record holds a mate |
   | `WRONG_BEST`, `WRONG_SIDE`, `WRONG_RESULT` | "the best move is X", "X was the best", "White played X", "Black won" against the records |
   | `WRONG_PIECE` | a move described with another piece, as "Nd5 (the rook…)" |
   | `WRONG_MOVE_NUMBER` | "16...Qc6" where the records hold 8...Qc6; a claim may also name a half-move as "ply 16", never as "move 16" |
   | `WRONG_SIDE` (chances) | a winning chance given to the side that did not make the move of its record |
   | `ANNOTATION` | a board arrow named by a record that holds no move |
   | `UNSAFE_CONTENT` | HTML, a link or code |
   | `WRONG_LANGUAGE` | Vietnamese asked, English given, or the reverse |

5. **One repair.** With problems, the model gets its answer back with the list of problems once. A second failure, a
   timeout or a model error gives the **template answer** (`template.py`), marked `fallback` with the reasons. With no
   model at all the answers are marked `template`. The template answers pass the same validator; the page always says
   which kind of answer it shows.

The checks are deterministic and cannot prove prose right. Interpretation is labelled in `uncertainties`, and a sample
of answers is read by a person (`docs/analysis/coach-rubric.md`). There is no claim of zero hallucinations.

## Practice and plan

* **Practice positions** (`training.py`): the player's own mistakes, blunders and misses with a drop of at least 10
  winning-chance points and a stored best line. Every stored candidate within 3 points of the best is accepted. Another
  legal move is accepted only after Stockfish checks it now (depth 16, 3 s) and is then stored as a verified answer;
  without Stockfish it is "unverified", neither right nor wrong. Solutions and the move of the game never leave the
  server before the position is solved or revealed. Hints go theme → piece → square, never the move.
* **Study plan** (`plan.py`): plain arithmetic over completed reviews. Recurring weaknesses (weakest phase, blunders per
  game, a missed tactic theme, errors under 30 s on the clock) only with at least five reviewed games; below that the
  plan says the sample is limited. A seven-day plan follows from them. Progress compares average accuracy of older and
  recent reviewed games; no rating is estimated or promised.

## Setting up the model

```sh
brew install ollama
brew services start ollama        # or: ollama serve
ollama pull gemma4:e4b            # the default model, 9.5 GB; qwen3.5:4b is a lighter one, 4 GB
sh scripts/doctor                 # says whether the guide uses the model or templates
```

| Variable | Default | Range |
|---|---|---|
| `CHESS_LAB_COACH_MODEL` | `gemma4:e4b` (empty: templates only) | any installed Ollama model |
| `CHESS_LAB_COACH_URL` | `http://127.0.0.1:11434` | this Mac only |
| `CHESS_LAB_COACH_SECONDS` | 180 | 10–900 per model call |
| `CHESS_LAB_COACH_TOKENS` | 1400 | 100–4000 output tokens |
| `CHESS_LAB_COACH_CONTEXT` | 8192 | 2048–32768 tokens |

At most `CHESS_LAB_QUEUE` questions wait; one is answered at a time; each can be cancelled.

## Choice of the default model

`gemma4:e4b`, measured on the owner's Mac (Apple M3, 16 GB, other apps open) with `tests/live/coach.py`, which asks
eleven questions of every kind in both languages on five real reviewed games, against `qwen3.5:4b`, `qwen3:4b` and
`qwen3.5:9b`.
Results, the rubric and the failures found: `docs/analysis/coach-rubric.md`.

## Privacy

Everything stays on this Mac: the model runs locally, nothing is sent elsewhere, and there is no remote provider to
enable. Questions, answers, practice positions and attempts are stored in the local database, can be downloaded as JSON
(`GET /api/v1/coach/export`, "Tải về" on the practice page) and deleted per game, per player or all at once. The export
holds no setting, path or address.
