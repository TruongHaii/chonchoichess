# Third-party components

Checked on 2026-12-11 against the installed packages. Exact versions and hashes are in `apps/api/requirements.lock` and `apps/web/package-lock.json`.

Chốn Chơi Chess itself is licensed GPL-3.0-or-later ([LICENSE](../../LICENSE)), chosen by the owner on 2026-12-28 because the API imports python-chess (GPL-3.0-or-later) and reviews run Stockfish (GPL-3.0). Every component below is compatible with that licence. Anyone who passes the app on must offer its source under the same licence.

## Assets and data in this repository

| Item | Source | Licence | Changes |
|---|---|---|---|
| Chess pieces, `apps/web/public/pieces.svg` | Colin M.L. Burnett ("Cburnett"), [Wikimedia Commons](https://commons.wikimedia.org/wiki/Category:SVG_chess_pieces), taken from python-chess 2.0.0 | BSD 3-Clause, chosen from the author's GFDL, BSD and GPL options | Combined into one file, names changed |
| Openings, `apps/api/app/analysis/data/` | [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) at `48a8c0e733facfdc9a3723fe882e51ec28014074` | CC0-1.0 | Indexed by position with `scripts/build_openings.py`. File hashes are in `SOURCE.json` |
| App mark, `apps/web/public/mark.svg` | Made for this project | | |

The Opera Game (Morphy, 1858) in the browser tests is in the public domain.

## Programs

| Item | Version | Licence | Use |
|---|---|---|---|
| [Stockfish](https://stockfishchess.org) | 19, installed by the user with Homebrew | GPL-3.0 | Separate process. Not part of this repository |
| Chromium for Playwright | 159 | BSD-3-Clause and others | Only for the browser tests, downloaded by Playwright |
| [Ollama](https://ollama.com) | 0.40.21, installed by the user with Homebrew | MIT | Optional. Runs the AI guide's model as a separate local server. Not part of this repository |
| Gemma 4 E4B (`gemma4:e4b`), Qwen 3.5 4B (`qwen3.5:4b`), Qwen3 4B (`qwen3:4b`) | as published in the Ollama library, downloaded by the user with `ollama pull` | Apache-2.0 | Optional. The model of the AI guide. Not part of this repository |

## Python packages

| Package | Version | Licence |
|---|---|---|
| [chess](https://github.com/niklasf/python-chess) | 2.0.0 | GPL-3.0-or-later |
| [FastAPI](https://github.com/fastapi/fastapi) | 0.166.0 | MIT |
| [Pydantic](https://github.com/pydantic/pydantic) | 2.14.4 | MIT |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) | 2.1.10 | MIT |
| [Alembic](https://github.com/sqlalchemy/alembic) | 1.20.1 | MIT |
| [Uvicorn](https://github.com/encode/uvicorn) | 0.56.0 | BSD-3-Clause |
| [HTTPX](https://github.com/encode/httpx) | 0.29.0 | BSD-3-Clause |
| [pytest](https://github.com/pytest-dev/pytest) | 9.2.0 | MIT, tests only |

Their dependencies are under MIT, BSD, Apache-2.0, PSF-2.0 and, for certifi, MPL-2.0.

## Website packages

| Package | Version | Licence |
|---|---|---|
| [React and React DOM](https://github.com/facebook/react) | 19.3.1 | MIT |
| [React Router](https://github.com/remix-run/react-router) | 8.5.4 | MIT |
| [TanStack Query](https://github.com/TanStack/query) | 5.108.7 | MIT |
| [chess.js](https://github.com/jhlywa/chess.js) | 1.4.0 | BSD-2-Clause |
| Vite, Vitest, TypeScript, Playwright, jsdom, Testing Library, openapi-typescript | see the lock file | MIT or Apache-2.0, development only |

Their dependencies are under MIT, ISC, BSD, Apache-2.0, BlueOak-1.0.0, CC0-1.0, Python-2.0 and, for the CSS tools of the build, MPL-2.0.

## Public data

Profiles and finished games come from the [public Chess.com API](https://www.chess.com/news/view/published-data-api), only for names the user enters, one request at a time. They stay on the user's computer. The project is not affiliated with Chess.com, Lichess or Garanmath.

## BSD 3-Clause licence of the chess pieces

Copyright © Colin M.L. Burnett

Redistribution and use in source and binary forms, with or without modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this list of conditions and the following disclaimer.
2. Redistributions in binary form must reproduce the above copyright notice, this list of conditions and the following disclaimer in the documentation and/or other materials provided with the distribution.
3. Neither the name of the copyright holder nor the names of its contributors may be used to endorse or promote products derived from this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
