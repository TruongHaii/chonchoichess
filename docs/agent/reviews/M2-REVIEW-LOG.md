# Milestone 2 review log

## Official round on `2c228ac`, 2026-12-14

`./lab verify 2` passed: `sh scripts/verify-milestone 2` (261 API, 11 browser, 19 live checks) and `./lab test` (163,
2 skipped: the real login service and launch services, which need the owner's session). Evidence: `e72428a` on
`m2/integration`. An earlier attempt on 2026-12-13 stopped at a network-only lock test that could not resolve pypi.org;
it is kept on the local branch `round2-dns` of the run copy and was not a code finding.

Both reviews failed. Held for the owner, not repaired, as the owner asked:

| Point | By | State |
|---|---|---|
| `games.py:111-127`, `history.py:105-109, 165-172`: the Lichess month list is computed locally and kept fresh for an hour, so a month that begins inside that hour is treated as empty; 1 January can show a certain zero though games were played | Claude and Codex | Held |
| `history.py:97-103, 115-126`, `lichess.py:58-64`: a Lichess correspondence game started on 29 November and finished on 2 December is missed on 2 December when November was never downloaded | Codex | Held |
| `routes/__init__.py:65-67`, `history.py:78-81`: the history cursor is signed with filters and sort but not the player, so a cursor of Chess.com `gamma` is accepted for `lichess:gamma` | Codex | Held |
| `Workspace.tsx:34-35`, `useCover.ts:9-15`: a deep link to an older game not yet downloaded stays in an error state after coverage imports it, because only `['games', …]` is refreshed | Codex | Held |
| `history.py:166-169`, `games.py:104-127, 415-425`: a Lichess calendar request waiting on the profile can recreate a profile the user deleted meanwhile | Codex | Held |

### Repair, 2026-12-14

Fixed at the owner's word, each with a test that failed first:

| Point | Fix |
|---|---|
| Lichess month rollover | A month missing from the Lichess list, which is made here, is never taken as empty; the list itself is fresh only until the next UTC month begins |
| Lichess correspondence game from a month never downloaded | Before a Lichess day is called certain, every earlier month since the account began must have been downloaded once. The existing "load more months" button continues long histories. A game still going at the last download of its month stays the known limit of ADR 0004 |
| Cursor not tied to the player | The cursor signature now includes the player |
| Deep link stays in error | A finished coverage download also reads again every game detail that had failed |
| Deleted profile recreated | Only a first import creates a player. A month list that arrives after a deletion is refused with `PLAYER_NOT_IMPORTED`, for Chess.com and Lichess |

## Official round on `1427eb9`, 2026-12-14

`./lab test` passed (166, 2 skipped). `sh scripts/verify-milestone 2` failed on one live check, so there were no reviews:
"calendar and list agree on Lichess games in December 2024". The repair above requires every earlier Lichess month
to be downloaded once before a day is certain; `thibault` has more than 100 months, and one coverage request
downloads 12, so December 2024 stays incomplete after the one request the live check makes. The behaviour is honest
(no false zero) but costs about ten "load more" presses for an old Lichess account. Held for the owner's choice,
not repaired again: keep this rule and change the live check, or download a Lichess player's correspondence games in
one separate request instead of every earlier month.
