# Usage

What is known about who uses Chốn Chơi Chess, from numbers that exist without tracking anyone. The app has no
telemetry and will not get any (README, ROADMAP.md). Updated 2026-12-28.

## Numbers

| Source | Figure | Value | What it means |
|---|---|---|---|
| GitHub | Stars, forks, watchers | 0, 0, 0 | Nobody outside the project follows the repository yet |
| GitHub, last 14 days | Page views | 126 views by 4 people | Mostly the owner and the development agents |
| GitHub, last 14 days | Clones | 428 by 160 sources | Mostly automated: crawlers and mirrors clone public repositories. Not a count of users |
| chonchoichess.com | Players looked up | 2 | Chess.com or Lichess names entered on the public site |
| chonchoichess.com | Games imported | 52 | Finished games downloaded for those players |
| chonchoichess.com | Reviews finished | 5 | Games reviewed by Stockfish on the public site |

The public site counts nothing about people: it stores the games and reviews it needs to show, under a random browser
cookie, and forgets a browser after 30 days (docs/public-site.md). Its count of browsers is not a count of visitors,
because every health check and crawler without a cookie counts as a new one, so it is left out.

Real adoption is therefore still unknown, and close to zero outside the owner. The local app, the main product, sends
nothing anywhere by design, so its users can only be known if they say so, for example by starring the repository or
opening an issue.

## Refresh the numbers

On the owner's Mac, with the GitHub CLI logged in to an account with push access:

```sh
gh api repos/TruongHaii/chonchoichess --jq '{stars:.stargazers_count,forks:.forks_count,watchers:.subscribers_count}'
gh api repos/TruongHaii/chonchoichess/traffic/views --jq '{views:.count,unique:.uniques}'
gh api repos/TruongHaii/chonchoichess/traffic/clones --jq '{clones:.count,unique:.uniques}'
sqlite3 -readonly "$CHESS_LAB_PUBLIC_DB" "select count(*) from player; select count(*) from game; select count(*) from analysis_run where status='completed';"
```

GitHub keeps traffic for 14 days only; write the figures here when they are refreshed.
