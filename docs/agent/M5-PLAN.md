# Milestone 5 plan: a public site on the owner's Mac

Status: **proposal, not approved.** Nothing here is built until the owner approves this plan. Going live needs the
same gates as every milestone: `sh scripts/verify-milestone 5`, both independent reviews and the owner's approval.

## Owner's decision (2026-12-15)

- The site is public: anyone can open https://chonchoichess.com without an account.
- It runs on the owner's Mac. No rented server, CPU or GPU. The only cost is the domain (about $10–11 a year).
- This changes the project rule "everything local, no deployment before M1–M4 are approved" for this one purpose.
  Everything still runs on the Mac; GitHub stays source control and backup. No workflow files, runners or containers.

## Shape

```
visitor ──https──> Cloudflare (free: TLS, DDoS and bot protection, one rate-limit rule)
                      │  outbound tunnel started by the Mac; no open port, the home IP stays hidden
                      ▼
              cloudflared on the Mac ──> public copy  127.0.0.1:8200  .runtime/public/   (CHESS_LAB_PUBLIC=1)
owner ──────────────────────────────────> own site     127.0.0.1:8100  .runtime/          (unchanged)
```

- **Two copies, two databases.** The owner's site keeps its data, AI guide and every feature. The public copy has
  its own database under `.runtime/public/` and never reads the owner's.
- The tunnel only reaches port 8200. Its settings and keys live in `~/.cloudflared`, never in Git.
- The public copy starts at login (a LaunchAgent in `~/Library/LaunchAgents`, outside Git); the Mac must stay on
  and awake (Energy settings: prevent sleep on power adapter).

## Work

| Task | What | Tests |
|---|---|---|
| M5-MODE | `CHESS_LAB_PUBLIC=1` and `CHESS_LAB_PUBLIC_ORIGIN=https://chonchoichess.com`: the host and origin checks accept that origin only in public mode; HTTPS-only cookies; the visitor's address is read from `CF-Connecting-IP` only on loopback | host and origin accepted and refused in each mode |
| M5-VISITOR | Each browser gets an anonymous visitor id (signed, HttpOnly, Secure, SameSite=Lax cookie). Recent players, saved moves, PGN imports, practice and plan belong to that visitor. Public game data (Chess.com, Lichess) and engine reviews are shared and reused, as today | two visitors never see or delete each other's data |
| M5-SAFE | In public mode: no "delete player", no "delete everything", no Resources page or engine settings, no file paths or versions in errors; deleting only the visitor's own data | every delete route refused or limited to the visitor |
| M5-LIMITS | Per visitor: one review at a time, a number of reviews and imports per hour, PGN size limit. For the whole copy: a short queue and "busy, try again later" when full, Quick and Standard only (no deep checks), Stockfish limited to a share of the CPU so the Mac stays usable, tools limited. Chess.com and Lichess downloads shared and paced | limits, queue full, fair order between visitors |
| M5-AI | The AI guide is off in the public copy; the page says it is not available. (Optionally later: a few questions a day per visitor.) | the guide refuses and the page explains |
| M5-PRIVACY | A short privacy page in Vietnamese and English: what is stored (usernames looked up, games, reviews), no passwords, visitor data deleted after 30 days without a visit, how to clear it now. Logs keep no IP addresses | retention job, log content |
| M5-OPS | `scripts/public` starts the public copy; a written setup for `cloudflared`, the DNS record, Cloudflare bot protection and the rate-limit rule; a health check and a way to switch the public copy off at once | start, stop and switch-off checks |
| M5-QA | Full earlier suites, a two-browser test through the real domain from a phone on mobile data, a security review of the public copy, and a check that the owner's site and data are untouched | live smoke reported separately |

## What the owner does

1. Create a free Cloudflare account and buy chonchoichess.com there (about $10–11 a year).
2. Approve this plan.
3. Run `cloudflared tunnel login` when asked (it opens the browser).
4. Approve the milestone after its checks and reviews.

## Limits to know

- One Mac serves everyone: with many visitors at once, reviews wait in the queue.
- The site is down when the Mac sleeps, is off or loses its connection.
- Chess.com and Lichess limit how fast one address may download; heavy use may slow imports for everyone.
- M0–M4 are still held with review points; the public copy inherits them until they are fixed.
