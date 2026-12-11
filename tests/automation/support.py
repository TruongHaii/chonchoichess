"""Disposable projects that run the real coordinator, worker, Git and sandbox with fake CLIs."""
import json
import os
from pathlib import Path
import pty
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / 'automation'))
import evidence
import live_smoke

os.environ.update(live_smoke.OWN_GIT)  # no owner settings such as commit signing in any fixture

FAKE = r'''#!%s
import json, os, signal, subprocess, sys, time
from pathlib import Path
home = Path(__file__).resolve().parent; me = Path(__file__).name; args = sys.argv[1:]
if me == 'codex' and args[:2] == ['login', 'status']: print('Logged in using ChatGPT'); sys.exit()
if me == 'claude' and args[:2] == ['auth', 'status']:
    print(json.dumps(dict(loggedIn=True, authMethod='claude.ai', apiProvider='firstParty'))); sys.exit()
prompt = sys.stdin.read(); role = 'review' if prompt.splitlines()[1].startswith('Independently review') else 'implement'
n = len(list(home.glob('prompt-*'))); (home / f'prompt-{n}').write_text(prompt)
with (home / 'calls').open('a') as f: f.write(f'{me} {role}\n')
(home / 'pid').write_text(str(os.getpid()))
def edit(**files): return dict(files=[dict(path=k.replace('__', '/'), content=v) for k, v in files.items()], summary='')
PASS = dict(verdict='PASS', findings=[])
def fail(*found): return dict(verdict='FAIL', findings=list(found))
code = 0; scope = dict(globals()); exec((home / 'behave.py').read_text(), scope); reply, code = scope['reply'], scope['code']
text = reply if isinstance(reply, str) else json.dumps(reply)
if me == 'codex':
    # The real CLI logs the prompt too. Only error events may be read as provider errors.
    print(json.dumps(dict(type='item.completed', text=prompt))); print(prompt, file=sys.stderr)
    if code: print(json.dumps(dict(type='turn.failed', error=dict(message=text))))
    else: Path(args[args.index('-o') + 1]).write_text(text)
else:
    print(json.dumps(dict(type='result', subtype='success', is_error=bool(code), result=text,
                          **({} if isinstance(reply, str) else dict(structured_output=reply)))))
sys.exit(code)
''' % sys.executable
GOOD = "reply = PASS if role == 'review' else edit(src__answer=str(n))"


def task(key='T1', milestone=1, owner='codex', deps=(), verify=('test', '-f', 'src/answer'), **extra):
    return dict(dict(id=key, milestone=milestone, owner=owner, dependencies=list(deps), scope=['src'],
                     acceptance='create src/answer', verify=list(verify)), **extra)


class Project(unittest.TestCase):
    def make(self, *tasks, behave=GOOD, approve=True, files=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.root, self.bin = home / 'project', home / 'bin'
        self.bin.mkdir()
        for name in ('automation', 'docs/agent', 'tests/automation'):
            shutil.copytree(SOURCE / name, self.root / name, ignore=shutil.ignore_patterns('__pycache__', 'reviews', 'evidence', 'completed.json'))
        for name in ('lab', '.gitignore', 'AGENTS.md', 'CLAUDE.md'):
            shutil.copy2(SOURCE / name, self.root)
        (self.root / 'docs/agent/tasks.json').write_text(json.dumps(tasks or [task()]))
        for name, text in (files or {}).items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        for name in ('codex', 'claude'):
            (self.bin / name).write_text(FAKE)
            (self.bin / name).chmod(0o755)
        self.behave(behave)
        self.env = dict(os.environ, PATH=f'{self.bin}:{os.environ["PATH"]}', PYTHONDONTWRITEBYTECODE='1')
        if sys.platform != 'darwin':
            self.env['LAB_ALLOW_UNSANDBOXED'] = '1'
        self.git('init', '-q', '-b', 'work-branch')
        self.git('config', 'commit.gpgsign', 'false')  # also for a launchd job, which gets only PATH
        self.git('config', 'user.name', 'Simulation')
        self.git('config', 'user.email', 'simulation@example.invalid')
        self.commit('base')
        self.lab('setup')
        if approve:
            self.evidence(0)
            self.lab('approve', '0', say='APPROVE M0')

    def behave(self, code):
        (self.bin / 'behave.py').write_text(code)

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, text=True, capture_output=True, check=True).stdout.strip()

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-q', '--allow-empty', '-m', message)

    def evidence(self, n, reviews=('codex', 'claude'), checks=None):
        code = ('import sys; sys.path.insert(0,"automation"); import control, evidence; head=control.git("rev-parse", "HEAD"); '
                'names=control.required(%d); evidence.store(control.ROOT, %d, head, checks={k: dict(result="pass", exit=0, revision=head) for k in names}); '
                'evidence.store(control.ROOT, %d, head, reviews={k: dict(verdict="PASS", findings=[], revision=head) for k in %r})' % (n, n, n, tuple(reviews)))
        subprocess.run([sys.executable, '-c', code], cwd=self.root, env=self.env, check=True)
        path = self.root / f'docs/agent/evidence/m{n}.json'
        data = json.loads(path.read_text())
        for name, row in (checks or {}).items():
            data['checks'][name].update(row)
        for row in data['reviews'].values():
            row['checks'] = evidence.seen(data)
        path.write_text(json.dumps(data))
        self.commit(f'evidence {n}')

    def popen(self, *args):
        return subprocess.Popen([sys.executable, 'automation/control.py', *args], cwd=self.root, env=self.env,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def lab(self, *args, say=None, ok=True):
        command = [sys.executable, 'automation/control.py', *args]
        options = dict(cwd=self.root, env=self.env, text=True, capture_output=True, timeout=120)
        if say is None:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, **options)
        else:
            master, slave = pty.openpty()
            try:
                os.write(master, (say + '\n').encode())
                result = subprocess.run(command, stdin=slave, **options)
            finally:
                os.close(slave)
                os.close(master)
        if ok is not None:
            self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def status(self):
        return json.loads(self.lab('status').stdout)

    def job(self, key='T1'):
        return next(j for j in self.status()['jobs'] if j['id'] == key)

    def calls(self):
        path = self.bin / 'calls'
        return path.read_text().splitlines() if path.exists() else []

    def prompt(self, n):
        return (self.bin / f'prompt-{n}').read_text()

    def sql(self, query):
        db = sqlite3.connect(self.root / '.git/chess-lab/queue.sqlite')
        with db:
            rows = db.execute(query).fetchall()
        db.close()
        return rows

    def checkpoint(self, key='T1'):
        return json.loads((self.root / f'.git/chess-lab/workers/{key}/checkpoint.json').read_text())

    def wait(self, condition, seconds=30):
        end = time.time() + seconds
        while time.time() < end:
            if condition():
                return
            time.sleep(.05)
        self.fail('condition was not reached')


def alive(pid):
    state = subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(state) and not state.startswith('Z')
