"""Run child processes with tree cleanup that also survives a killed coordinator."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import threading
import uuid

MAX_OUTPUT = 2_000_000
MAX_ERRORS = 65_536


def environment(extra=None):
    """Positive list: provider keys, base URLs, profiles and routing flags never pass."""
    base = {k: os.environ[k] for k in ('HOME', 'PATH', 'USER', 'LANG', 'LC_ALL', 'TMPDIR') if k in os.environ}
    return {**base, **(extra or {})}


def _table():
    """{pid: (parent, group, start time)} for every process."""
    rows = subprocess.run(['ps', '-axo', 'pid=,ppid=,pgid=,lstart='], capture_output=True, text=True, env={**os.environ, 'LC_ALL': 'C'}).stdout
    return {int(r[0]): (int(r[1]), int(r[2]), ' '.join(r[3:])) for r in map(str.split, rows.splitlines()) if len(r) == 8}


def started(pid):
    return _table().get(pid, (0, 0, ''))[2]


def kill(pids):
    for pid in set(pids) - {os.getpid()}:
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def marked(marker):
    """PIDs whose environment carries this run's marker. Covers children that detached between samples.
    macOS hides the environment of its own system binaries, so those are covered by Watch only."""
    rows = subprocess.run(['ps', 'axeww', '-o', 'pid=,command='], capture_output=True, text=True, errors='replace').stdout
    return [int(row.split()[0]) for row in rows.splitlines() if f'LAB_RUN={marker}' in row]


def family(rows, pid, known=()):
    """The process, its group, and descendants of anything already known to belong to it."""
    found = {pid, *known} | {p for p, (_, group, _) in rows.items() if group == pid}
    while more := {p for p, (parent, _, _) in rows.items() if parent in found} - found:
        found |= more
    return found


def kill_tree(pid):
    kill(family(_table(), pid))


class Watch(threading.Thread):
    """Remember descendants while their parents live, so daemons can be stopped after a normal exit."""

    def __init__(self, pid):
        super().__init__(daemon=True)
        self.pid, self.start_time, self.seen, self.done = pid, started(pid), {}, threading.Event()

    def sample(self):
        rows = _table()
        if rows.get(self.pid, (0, 0, self.start_time))[2] != self.start_time:
            del rows[self.pid]
        # A recorded PID counts only while its start time matches, so a reused PID is never touched.
        known = [p for p, start in self.seen.items() if p in rows and rows[p][2] == start]
        self.seen.update({p: rows[p][2] for p in family(rows, self.pid, known) if p in rows and p != os.getpid()})

    def run(self):
        while not self.done.wait(.2):
            self.sample()

    def stop(self):
        self.done.set()
        self.join()
        for _ in range(3):
            self.sample()
            rows = _table()
            alive = [p for p, start in self.seen.items() if p in rows and rows[p][2] == start]
            if not alive:
                return
            kill(alive)


class Registry:
    """One JSON file naming the live child, so a restart can stop what a crash left."""

    def __init__(self, path):
        self.path = Path(path)

    def set(self, marker, pid=None):
        """Called before the start with the marker alone, so a crash right after it is covered too."""
        self.path.write_text(json.dumps(dict(marker=marker, pid=pid, started=started(pid) if pid else '')))

    def clear(self):
        self.path.unlink(missing_ok=True)

    def reap(self):
        try:
            row = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return False
        stale, left = False, marked(row['marker']) if row.get('marker') else []  # older files have no marker
        if row['pid']:
            alive = started(row['pid'])
            members = [p for p, (_, group, _) in _table().items() if group == row['pid']]
            # A reused PID has a different start time. An orphaned group keeps its ID reserved.
            stale = alive == row['started'] if alive else bool(members)
            if stale:
                kill_tree(row['pid'])
        kill(left)
        self.clear()
        return stale or bool(left)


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
        marker = uuid.uuid4().hex
        env = {**(env if env is not None else environment()), 'LAB_RUN': marker}
        if registry:
            registry.set(marker)
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                env=env, start_new_session=True)
        watch = Watch(proc.pid)
        try:
            if registry:
                registry.set(marker, proc.pid)
            watch.start()
            proc.communicate(prompt.encode() if prompt is not None else None, timeout=timeout)
        except BaseException:
            kill_tree(proc.pid)
            proc.wait()
            raise
        finally:
            if watch.ident:
                watch.stop()
            kill(marked(marker))
            if registry:
                registry.clear()
        return proc.returncode, tail(out, MAX_OUTPUT), tail(err, MAX_ERRORS)


def checked(argv, cwd, **kwargs):
    code, output, errors = run(argv, cwd, timeout=300, **kwargs)
    if code:
        raise RuntimeError(f'{argv[0]} {argv[1]} exited {code}: {errors.strip()[-300:]}')
    return output.strip()
