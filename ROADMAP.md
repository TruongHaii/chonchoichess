# Roadmap

Where Chốn Chơi Chess is going. Updated 2026-12-28. The state of the checks is in docs/agent/STATUS.md; how to help is
in [CONTRIBUTING.md](CONTRIBUTING.md); what is known about its use, in docs/usage.md. Items marked *help wanted* are
open to contributors.

## Done

1. **Game review** (milestones 0 and 1): finished Chess.com games, reviewed by Stockfish on your computer, with
   accuracy, move labels, the best line and a board to replay.
2. **History** (milestone 2): a calendar of your games with periods and filters, Lichess games beside Chess.com.
3. **Analysis toolbox** (milestone 3): engine tools on any position of a reviewed game and an overview of a player.
4. **AI guide and practice** (milestone 4): explanations of your reviewed games and practice built from your own
   mistakes, with a local model through Ollama. Nothing leaves your computer.
5. **Public site** (milestone 5): https://chonchoichess.com, a second copy served from the owner's Mac.

## Now

- **Owner review of milestones 0 to 5**, then the first release. Only the owner approves milestones.
- **Accuracy closer to Chess.com.** The game accuracy is fitted to Chess.com's published accuracies and is usually a
  few points away. Next: a repeatable engine setting (fixed engine, one thread, fixed depth or nodes) chosen by
  measurement, a new fit on a larger set of games, and the measured gap published in docs/analysis/accuracy-fit.md.
  An exact match is not possible: Chess.com's Game Review formula and its engine (Torch) are not public.
- **Lichess correspondence games.** Import them with one extra request per player, as decided. *help wanted*

## Next

- **Other systems.** The app is tested only on Apple Silicon Macs. Run it on Intel Macs, Linux and Windows (WSL) and
  fix what breaks. *help wanted*
- **Other browsers.** The browser tests run on Chromium only. Add Safari (WebKit) and Firefox. *help wanted*
- **Read the AI guide's answers.** The checks prove every move and number of an answer, not the explanation around
  them. Native Vietnamese readers can rate answers with docs/analysis/coach-rubric.md. *help wanted*
- **Optional engines.** The tools for LCZero, Maia and Syzygy tablebases are tested without the real programs. Test
  them with real installations. *help wanted*

## Not planned

- Accounts, cloud hosting, telemetry or paid features. The app stays local-first and free.
- Analysing games in progress. Only finished games are reviewed.
- Copying Chess.com's private review service.
