# Benchmark

Run with `.venv/bin/python tests/live/benchmark.py` on 2026-12-11. The games are Stockfish against itself, the app runs as its own process, and nothing else heavy ran at the same time. A change of more than 20 % on the same Mac is worth a look. Nothing here is a promise for another computer.

Apple M3, macOS-26.6.2-arm64-arm-64bit-Mach-O, Python 3.14.6, Stockfish 19, 2 threads, 128 MB hash.

| Half-moves | Level | Cold | Per half-move | From the cache | Peak memory, app | Peak memory, Stockfish |
|---|---|---|---|---|---|---|
| 20 | quick | 4.1 s | 0.21 s | 7 ms | 112 MB | 528 MB |
| 20 | standard | 37.1 s | 1.85 s | 7 ms | 112 MB | 528 MB |
| 80 | quick | 18.4 s | 0.23 s | 13 ms | 110 MB | 528 MB |
| 80 | standard | 222.0 s | 2.77 s | 15 ms | 109 MB | 528 MB |
| 160 | quick | 46.2 s | 0.29 s | 22 ms | 111 MB | 488 MB |
| 160 | standard | 544.6 s | 3.40 s | 23 ms | 113 MB | 485 MB |

The Mac has 16 GB of memory. Long games take longer per half-move, because quiet positions with many pieces need more work at the same depth. The figure for Stockfish includes the 128 MB hash. Cancelling or stopping the app ended the engine within 0.3 s in the live check.
