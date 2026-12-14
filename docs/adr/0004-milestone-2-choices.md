# 0004 Choices in milestone 2

Accepted on 2026-12-11 for `m2/integration`. The owner can change any of them at the milestone review.

| Choice | Reason |
|---|---|
| Reading never downloads. The list and the calendar say what may be missing, and the page then asks for exactly those months | A failed download cannot look like a day without games, and stored games appear at once |
| A month is asked for again only after ten minutes, and only when its games could still change | Chess.com can be a day late. Older months stay as they are |
| A period loads at most 12 months at a time. The user continues with a button | A range of many years would otherwise start a long download |
| A number is called complete only when every month of the period is certain | The specification asks for a total only with full coverage |
| Periods such as "last 7 days" are stored as words, chosen days as dates | Tomorrow the first ones mean other days |
| The filters are in the address and are kept for each player. The time zone is one setting for all | A link or a reload shows the same list |
| A cursor fits only the filters and the order it was made for | With other filters it would skip or repeat games |
| The time classes keep their English names in both languages, next to the refresh button | Decision of the owner on 2026-12-11, with a picture |
| `unknown` results can be asked for in the API but are not offered on the page | Only games with a certain result are stored, so the list would always be empty |
| Imported PGN games stay in their own list without a date | Their date header is not a reliable moment |
| Playing style and a player dashboard join milestone 3, Lichess joins milestone 2 | Decision of the owner on 2026-12-11 |
| A Lichess player is called `lichess:name` in addresses, storage and the API. A Chess.com player keeps the plain name | Neither site allows a colon, old links stay valid, and the same name on both sites stays two players |
| A Lichess month holds the games that began in it. A day also needs the month of the day before | The API filters only by the start of a game. Games other than correspondence last less than a day |
| A correspondence game that is still going when its month is downloaded for the last time is missed | Known limit. A month is downloaded again only while it can still change, as with Chess.com. Every earlier month must have been downloaded once before a Lichess day is called certain, so a game that began in a month never downloaded is not missed |
| Classical games count as Rapid, correspondence as Daily, ultra bullet as Bullet | The history has the four time classes of Chess.com |
| After a 429, Lichess is not asked again for a full minute | Lichess asks for exactly that |
| Migrations run with foreign keys off and check every link before they commit | SQLite changes a check by copying the table. With foreign keys on, removing the old copy would delete every move and review of every game. A copy of the owner's data came through unchanged |
