"""Know every Stockfish a test starts. Process lists are closed in the sandbox of the milestone gate, so each start is written down."""
import os
from pathlib import Path


def recorded(engine: str, folder: Path) -> tuple[str, Path]:
    """A command that notes its process number and then becomes the real engine."""
    notes, command = folder / "engines-started", folder / "stockfish-recorded"
    notes.touch()
    command.write_text(f'#!/bin/sh\necho $$ >> "{notes}"\nexec "{engine}"\n')
    command.chmod(0o755)
    return str(command), notes


def started(notes: Path) -> list[int]:
    return [int(line) for line in notes.read_text().split()]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def running(notes: Path) -> list[int]:
    return [pid for pid in started(notes) if alive(pid)]
