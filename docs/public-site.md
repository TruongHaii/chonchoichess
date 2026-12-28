# The public site on the owner's Mac (milestone 5)

https://chonchoichess.com is a second copy of the app on the owner's Mac, reached through a Cloudflare tunnel. The
only cost is the domain. Nothing on the router changes and the home address stays hidden: the Mac opens the tunnel to
Cloudflare, and Cloudflare brings visitors through it.

```
visitor ─https─> Cloudflare ─tunnel─> cloudflared on the Mac ─> public copy  127.0.0.1:8200  .runtime/public/
owner ─────────────────────────────────────────────────────────> own site     127.0.0.1:8100  .runtime/
```

## What visitors get and do not get

| | Owner's site (8100) | Public copy (8200) |
|---|---|---|
| Players, games, calendar, reviews, tools, dashboard, plan | yes | yes, shared by everyone: these are public games |
| PGN imports, bookmarks, practice | the owner's | each browser its own, deleted 30 days after its last visit |
| Reviews | quick, standard, deep, forced rerun | quick and standard, one at a time per visitor, a reused review is instant |
| AI guide, resource page, full export, deleting a player or a review | yes | no |
| Limits | none | per browser and per address (`app/public.py`), Cloudflare's own rule in front |
| Privacy page | | `/privacy`, Vietnamese and English |

## One-time setup

The owner does steps 1 and 3; the rest can be done for them.

1. **Domain.** Create a free Cloudflare account at dash.cloudflare.com and buy `chonchoichess.com` under
   Domain Registration (about $10–11 a year, renewed at cost).
2. **Connector.** `brew install cloudflared`
3. **Allow it.** `cloudflared tunnel login` opens the browser: choose `chonchoichess.com`. This puts a certificate in
   `~/.cloudflared/` (outside Git).
4. **Tunnel and name.**
   ```sh
   cloudflared tunnel create chonchoichess
   cloudflared tunnel route dns chonchoichess chonchoichess.com
   ```
   Then `~/.cloudflared/config.yml`, with the id that `create` printed:
   ```yaml
   tunnel: <TUNNEL-ID>
   credentials-file: /Users/<you>/.cloudflared/<TUNNEL-ID>.json
   ingress:
     - hostname: chonchoichess.com
       service: http://127.0.0.1:8200
     - service: http_status:404
   ```
5. **Start both at login.** macOS does not let login items read Documents, Desktop, Downloads or iCloud Drive (the
   copy fails with *Operation not permitted*), so give the public copy its own checkout outside them:
   ```sh
   git worktree add --detach ~/chonchoichess-public/site m5/public-site
   cd ~/chonchoichess-public/site && sh scripts/setup
   echo "CHESS_LAB_PUBLIC_DB=$HOME/chonchoichess-public/data/chess-lab.sqlite" > .env
   sh scripts/public install          # the public copy, now and at every login
   cloudflared service install        # the tunnel, from ~/.cloudflared/config.yml
   ```
   If the tunnel's login item exits at once, its `~/Library/LaunchAgents/com.cloudflare.cloudflared.plist` lacks the
   tunnel: set its `ProgramArguments` to `cloudflared tunnel run chonchoichess`, then
   `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.cloudflare.cloudflared.plist`.
6. **Cloudflare settings** (dashboard of the domain, all free):
   - SSL/TLS → Edge Certificates → *Always Use HTTPS*: on.
   - Security → Bots → *Bot Fight Mode*: on.
   - Security → WAF → Rate limiting rules → one rule: URI path starts with `/api/`, 100 requests per 10 seconds per
     IP, action *Block* for 10 seconds.
   - Rules → Redirect Rules → `www.chonchoichess.com/*` to `https://chonchoichess.com/${1}` (301), if `www` is wanted.
7. **Keep the Mac awake.** System Settings → Battery (or Energy) → Options → *Prevent automatic sleeping on power
   adapter when the display is off*. On a desktop Mac also *Start up automatically after a power failure*.

## Every day

| Want | Do |
|---|---|
| See whether it answers | `sh scripts/public status`, or open https://chonchoichess.com |
| Switch the public site off at once, and after restarts | `sh scripts/public off` (visitors see Cloudflare's error page) |
| Switch it on again, also at every login | `sh scripts/public install` |
| Stop the tunnel too, and keep it off after restarts | `launchctl bootout gui/$(id -u)/com.cloudflare.cloudflared; launchctl disable gui/$(id -u)/com.cloudflare.cloudflared` |
| Start the tunnel again | `launchctl enable gui/$(id -u)/com.cloudflare.cloudflared; launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.cloudflare.cloudflared.plist` |
| Read its log | `.runtime/public/server.log` (no IP addresses or player names) |
| Update after new code | `git pull`, then `sh scripts/public install` (it rebuilds the page) |

The public copy's database is `CHESS_LAB_PUBLIC_DB` from its `.env`, otherwise `.runtime/public/chess-lab.sqlite`, never in Git.
Off saves energy: with both switched off nothing of the site runs. Deleting it starts the public copy
empty; the owner's data is elsewhere.

## Settings

Environment variables, read by `scripts/public`; the defaults suit one Mac.

| Variable | Default | Meaning |
|---|---|---|
| `CHESS_LAB_PUBLIC_ORIGIN` | `https://chonchoichess.com` | the only name and origin the copy answers besides this computer |
| `CHESS_LAB_PUBLIC_PORT` | 8200 | the tunnel's target |
| `CHESS_LAB_PUBLIC_THREADS`, `…_HASH_MB` | 2, 128 | Stockfish's share of the Mac |
| `CHESS_LAB_PUBLIC_QUEUE` | 8 | reviews waiting at once, for everybody; more get "busy, try again" |
| `CHESS_LAB_PUBLIC_JOB_SECONDS` | 900 | the longest a review may run |

## Limits to know

- One Mac serves everyone: when many review at once, reviews wait in the queue or are refused as busy.
- The site is down while the Mac sleeps, is off or is offline.
- Chess.com and Lichess limit how fast one address downloads; heavy use slows imports for everyone.

## Checks

`sh scripts/verify-milestone 5` runs every earlier check and `tests/live/public.py`: the public copy as its own
process with real Chess.com games and the real Stockfish, used by two visitors under the public name. The tunnel and
the domain are checked by hand once they exist: from a phone on mobile data, open the site, review a game, import a
PGN, and check in a second browser that the PGN is not there. Those results are reported apart from the automatic
ones.
