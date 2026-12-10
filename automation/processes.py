"""Run child processes with tree cleanup that also survives a killed coordinator."""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile

MAX_OUTPUT = 2_000_000


def environment(extra=None):
    """Positive list: provider keys, base URLs, profiles and routing flags never pass."""
    base = {k: os.environ[k] for k in ('HOME', 'PATH', 'USER', 'LANG', 'LC_ALL', 'TMPDIR') if k in os.environ}
    return {**base, **(extra or {})}


def _table():
    rows = subprocess.run(['ps', '-axo', 'pid=,ppid=,pgid='], capture_output=True, text=True).stdout
    return [tuple(map(int, line.split())) for line in rows.splitlines() if len(line.split()) == 3]


def started(pid):
    return subprocess.run(['ps', '-o', 'lstart=', '-p', str(pid)], capture_output=True, text=True,
                          env={**os.environ, 'LC_ALL': 'C'}).stdout.strip()


def kill_tree(pid):
    """Kill the process, its group and any descendant that moved to another group."""
    rows, found = _table(), {pid}
    found |= {p for p, _, group in rows if group == pid}
    while True:
        more = {p for p, parent, _ in rows if parent in found} - found
        if not more:
            break
        found |= more
    for target in found - {os.getpid()}:
        try:
            os.kill(target, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


class Registry:
    """One JSON file naming the live child, so a restart can stop what a crash left."""

    def __init__(self, path):
        self.path = Path(path)

    def set(self, pid):
        self.path.write_text(json.dumps(dict(pid=pid, started=started(pid))))

    def clear(self):
        self.path.unlink(missing_ok=True)

    def reap(self):
        try:
            row = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return False
        alive = started(row['pid'])
        members = [p for p, _, group in _table() if group == row['pid']]
        # A reused PID has a different start time. An orphaned group keeps its ID reserved.
        stale = alive == row['started'] if alive else bool(members)
        if stale:
            kill_tree(row['pid'])
        self.clear()
        return stale


def run(argv, cwd, prompt=None, timeout=900, env=None, registry=None):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                env=env if env is not None else environment(), start_new_session=True)
        try:
            if registry:
                registry.set(proc.pid)
            proc.communicate(prompt.encode() if prompt is not None else None, timeout=timeout)
        except BaseException:
            kill_tree(proc.pid)
            proc.wait()
            raise
        finally:
            if registry:
                registry.clear()
        out.seek(0)
        err.seek(0)
        output = out.read(MAX_OUTPUT + 1)
        if len(output) > MAX_OUTPUT:
            raise RuntimeError('subprocess output too large')
        return proc.returncode, output.decode(errors='replace'), err.read(65_536).decode(errors='replace')


def checked(argv, cwd, **kwargs):
    code, output, errors = run(argv, cwd, timeout=300, **kwargs)
    if code:
        raise RuntimeError(f'{argv[0]} {argv[1]} exited {code}: {errors.strip()[-300:]}')
    return output.strip()
