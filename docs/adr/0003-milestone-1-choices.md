# 0003 Choices in milestone 1

Accepted on 2026-12-11 for `m1/integration`. The owner can change any of them at the milestone review.

| Choice | Reason |
|---|---|
| Move rows are written when a game is first opened. Every game is still fully checked on import | A month can have 1,000 games. Only a few are opened |
| Tables and controls for tools, coach and training come with milestones 3 and 4 | Nothing on the screen pretends to work |
| The history can show one day of the user's own calendar, and the list switches between a player and imported PGNs | Decision of the owner on 2026-12-11, ahead of milestone 2 |
| The calendar, date ranges and filters by result, side and time class stay in milestone 2 | Their queries belong to the calendar contract |
| Live events are kept in memory for the last 20 reviews. The result is always read from the database | A client that reconnects after a restart gets the final state |
| One review runs at a time, with a short queue | Two engines would slow each other down and change results that depend on time |
| A game with a word that is not a move, comment or result is refused | Skipping it silently would change the game |
| A game that went on after an automatic draw (75 moves, fivefold repetition, too little material) is accepted and reviewed to its end | Older rules and other sites did not end it there. The record decides when a game ended |
| Imported PGN games belong to no player | They must not count as games of the selected profile |
| `Brilliant` and `Great` moves are saved automatically, apart from the user's own saved moves | Both can be removed |
| The address holds the selected game and half-move. A tried line has its own cursor and is not stored | A link or a reload opens the same position |
| The site is called Chốn Chơi Chess. The specification, settings, database and export format keep their internal names | Decision of the owner on 2026-12-11. Existing data and scripts keep working |
| TypeScript 5.9 instead of 7.0 | The generator of the API types does not support 7.0 yet |
| The browser tests use the Chromium that Playwright keeps in the user's cache folder. The sandbox may read that one folder and never write to it | It is a program like Python, Node.js and Stockfish, which are not part of the project either. A copy in each test folder would be about 300 MB |
| The installed site is served by the API on one port | One address, no proxy and no second process |
