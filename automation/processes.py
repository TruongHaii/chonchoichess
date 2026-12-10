"""Run child processes with tree cleanup that also survives a killed coordinator."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile

MAX_OUTPUT = 2_000_000
MAX_ERRORS = 65_536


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


def tail(file, size):
    """The end holds the result or the error, so long output loses its beginning."""
    end = file.seek(0, os.SEEK_END)
    file.seek(max(0, end - size))
    return file.read().decode(errors='replace')


def kill_inside(folder):
    """Kill processes still working in a folder, including ones that detached from their parent."""
    if not shutil.which('lsof'):
        return
    rows = subprocess.run(['lsof', '-w', '-d', 'cwd', '-Fpn'], capture_output=True, text=True).stdout.splitlines()
    pid, prefix = None, str(folder) + os.sep
    for row in rows:
        if row.startswith('p'):
            pid = int(row[1:])
        elif row.startswith('n') and (row[1:] + os.sep).startswith(prefix) and pid != os.getpid():
            kill_tree(pid)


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
            for pid, _, group in _table():
                if group == proc.pid:  # background children left by a normal exit
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
            if registry:
                registry.clear()
        return proc.returncode, tail(out, MAX_OUTPUT), tail(err, MAX_ERRORS)


def checked(argv, cwd, **kwargs):
    code, output, errors = run(argv, cwd, timeout=300, **kwargs)
    if code:
        raise RuntimeError(f'{argv[0]} {argv[1]} exited {code}: {errors.strip()[-300:]}')
    return output.strip()
