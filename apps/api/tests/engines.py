"""Know every Stockfish a test starts, without looking at any other process.

The stand-in command writes its process number down, locks a file and then becomes the real engine. The lock lasts
exactly as long as the process, so a number that macOS gave to another program later is never taken for an engine.
"""
import fcntl
from pathlib import Path
import sys

STAND_IN = """#!{python}
import fcntl, os
name = {folder!r} + "/engine-" + str(os.getpid())
mine = os.open(name + ".new", os.O_RDWR | os.O_CREAT)
fcntl.flock(mine, fcntl.LOCK_EX)
os.set_inheritable(mine, True)
os.rename(name + ".new", name)
os.execv({engine!r}, [{engine!r}])
"""


def recorded(engine: str, folder: Path) -> tuple[str, Path]:
    """The command to use as engine, and the folder that `started` and `running` need."""
    command, notes = folder / "stockfish-recorded", folder / "engines-started"
    notes.mkdir(exist_ok=True)
    command.write_text(STAND_IN.format(python=sys.executable, folder=str(notes), engine=engine))
    command.chmod(0o755)
    return str(command), notes


def started(notes: Path) -> list[int]:
    return [int(path.name.split("-")[1]) for path in notes.glob("engine-*[0-9]")]


def running(notes: Path) -> list[int]:
    return [pid for pid in started(notes) if _locked(notes / f"engine-{pid}")]


def _locked(path: Path) -> bool:
    with path.open() as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True
