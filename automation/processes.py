"""Run child processes with tree cleanup that also survives a killed coordinator."""
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid

# Git reads many variables that point it at another repository or settings file, whatever the working directory is, for
# example inside a Git hook or an alias. Only the owner's identity and the choice of the usual settings files are kept.
for _name in [name for name in os.environ if name.startswith('GIT_')]:
    if not re.fullmatch(r'GIT_(CONFIG_(GLOBAL|SYSTEM|NOSYSTEM)|(AUTHOR|COMMITTER)_(NAME|EMAIL))', _name):
        del os.environ[_name]

# No Git hooks in any child. A hooks path inside the project would run agent-written files outside the sandbox.
NO_HOOKS = {'GIT_CONFIG_COUNT': '1', 'GIT_CONFIG_KEY_0': 'core.hooksPath', 'GIT_CONFIG_VALUE_0': os.devnull}
os.environ.update(NO_HOOKS)

MAX_OUTPUT = 2_000_000
MAX_ERRORS = 65_536


def environment(extra=None):
    """Positive list: provider keys, base URLs, profiles and routing flags never pass."""
    base = {k: os.environ[k] for k in ('HOME', 'PATH', 'USER', 'LANG', 'LC_ALL', 'TMPDIR', 'GIT_CONFIG_GLOBAL', 'GIT_CONFIG_NOSYSTEM') if k in os.environ}
    return {**base, **NO_HOOKS, **(extra or {})}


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


def recent(since):
    """PIDs of processes that started after a run did. Nothing older can belong to it."""
    return [p for p, (_, _, start) in _table().items() if time.mktime(time.strptime(start)) >= since - 5]


def marked(marker, since):
    """PIDs whose environment carries this run's marker. Covers children that detached between samples.
    macOS hides the environment of its own system binaries, so those are covered by Watch only.
    Only this user's processes that started after the run did are looked at, and nothing but their PIDs is kept."""
    young = recent(since)
    if not young:
        return []
    ask = lambda *flags: dict(line.strip().split(' ', 1) for line in subprocess.run(['ps', *flags, '-o', 'pid=,command=', '-p', ','.join(map(str, young))],
                                                                                    capture_output=True, text=True, errors='replace').stdout.splitlines() if ' ' in line.strip())
    # `ps` writes the environment after the arguments. Only that part counts, so a marker that is just an argument is no match.
    both, arguments = ask('eww'), ask('ww')
    return [int(pid) for pid, line in both.items() if pid in arguments and line.startswith(arguments[pid])
            and any(word.startswith('LAB_RUN=') and marker in word[8:].split('.') for word in line[len(arguments[pid]):].split())]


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

    def __init__(self, pid, changed=lambda seen: None):
        super().__init__(daemon=True)
        self.pid, self.start_time, self.seen, self.done = pid, started(pid), {}, threading.Event()
        self.changed = changed

    def sample(self):
        rows = _table()
        reused = rows.get(self.pid, (0, 0, self.start_time))[2] != self.start_time
        # A recorded PID counts only while its start time matches, so a reused PID is never touched.
        known = [p for p, start in self.seen.items() if p in rows and rows[p][2] == start]
        found = {p: rows[p][2] for p in family(rows, None if reused else self.pid, known) if p in rows and p != os.getpid()}
        if not found.items() <= self.seen.items():
            self.seen.update(found)
            self.changed(self.seen)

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
        self.path, self.since = Path(path), time.time()

    def set(self, marker, seen=None):
        """Called before the start with the marker alone, so a crash right after it is covered too."""
        draft = self.path.with_name(self.path.name + '.new')
        draft.write_text(json.dumps(dict(marker=marker, since=self.since, seen=seen or {})))
        draft.replace(self.path)  # a crash never leaves half a record

    def clear(self):
        self.path.unlink(missing_ok=True)

    def reap(self):
        try:
            row = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return False
        left = set(marked(row['marker'], row.get('since', 0))) if row.get('marker') else set()
        # Only an exact PID and start time counts. After a reboot or a reused PID nothing matches.
        seen = {int(p): start for p, start in row.get('seen', {}).items()}
        if row.get('pid'):  # written by an older version
            seen[row['pid']] = row['started']
        rows = _table()
        for pid in (p for p, start in seen.items() if p in rows and rows[p][2] == start):
            left |= family(rows, pid)
        kill(left)
        self.clear()
        return bool(left)


def end(text, size):
    """The last part of a text, starting at a word: half a credential would escape redaction."""
    if len(text) <= size:
        return text
    text = text[-size:]
    cut = re.search(r'\s', text[:500]) or re.search(r'[^\w-]', text[:500])
    return text[cut.end():] if cut else text


def tail(file, size):
    """The end holds the result or the error, so long output loses its beginning."""
    length = file.seek(0, os.SEEK_END)
    file.seek(max(0, length - size - 1))
    return end(file.read().decode(errors='replace'), size)


def kill_inside(folder):
    """Kill processes still working in a disposable folder, including ones that detached from their parent.
    Only processes younger than the folder are looked at."""
    info = os.stat(folder)
    young = recent(getattr(info, 'st_birthtime', 0) or time.time() - 86400)
    if not shutil.which('lsof') or not young:
        return
    rows = subprocess.run(['lsof', '-w', '-a', '-d', 'cwd', '-p', ','.join(map(str, young)), '-Fpn'], capture_output=True, text=True).stdout.splitlines()
    pid, prefix = None, str(folder) + os.sep
    for row in rows:
        if row.startswith('p'):
            pid = int(row[1:])
        elif row.startswith('n') and (row[1:] + os.sep).startswith(prefix) and pid != os.getpid():
            kill_tree(pid)


def run(argv, cwd, prompt=None, timeout=900, env=None, registry=None):
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        marker, since = uuid.uuid4().hex, time.time()
        # A run inside another one carries both markers, so whoever cleans up after the outer run finds it too.
        chain = '.'.join(filter(None, (os.environ.get('LAB_RUN'), marker)))
        env = {**(env if env is not None else environment()), 'LAB_RUN': chain}
        if registry:
            registry.set(marker)
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                env=env, start_new_session=True)
        watch = Watch(proc.pid, (lambda seen: registry.set(marker, seen)) if registry else lambda seen: None)
        try:
            watch.sample()
            watch.start()
            proc.communicate(prompt.encode() if prompt is not None else None, timeout=timeout)
        except BaseException:
            kill_tree(proc.pid)
            proc.wait()
            raise
        finally:
            if watch.ident:
                watch.stop()
            kill(marked(marker, since))
            if registry:
                registry.clear()
        return proc.returncode, tail(out, MAX_OUTPUT), tail(err, MAX_ERRORS)


def checked(argv, cwd, **kwargs):
    code, output, errors = run(argv, cwd, timeout=300, **kwargs)
    if code:
        raise RuntimeError(f'{argv[0]} {argv[1]} exited {code}: {end(errors.strip(), 300)}')
    return output.strip()
