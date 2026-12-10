"""Reviewer harness: real control.py, worker.py and Git with fake codex/claude executables on PATH.

Each Lab is a disposable project in the system temp directory. No provider is contacted.
"""
import json, os, pty, shutil, sqlite3, stat, subprocess, sys, tempfile, time
from pathlib import Path
SRC = Path(__file__).resolve().parents[4]
FAKE = r'''#!%s
import json, os, subprocess, sys, time
from pathlib import Path
D = Path(__file__).resolve().parent; me = Path(__file__).name; a = sys.argv[1:]
if me == 'codex' and a[:2] == ['login', 'status']: print('Logged in using ChatGPT'); sys.exit()
if me == 'claude' and a[:2] == ['auth', 'status']:
    print(json.dumps(dict(loggedIn=True, authMethod='claude.ai', apiProvider='firstParty'))); sys.exit()
p = sys.stdin.read(); role = 'review' if p.startswith('Review candidate') else 'implement'
n = len((D/'calls').read_text().splitlines()) if (D/'calls').exists() else 0
with (D/'calls').open('a') as f: f.write(f'{me} {role} pid={os.getpid()}\n')
(D/f'prompt-{n}').write_text(p)
ns = dict(me=me, role=role, n=n, prompt=p, D=D, time=time, json=json, os=os, sys=sys)
exec((D/'behave.py').read_text(), ns)
r = ns['reply']
if me == 'codex': Path(a[a.index('-o')+1]).write_text(r)
else: print(r)
sys.exit(ns.get('code', 0))
''' % sys.executable
class Lab:
    def __init__(s, tasks=None, approve=True, behave=None):
        s.t = Path(tempfile.mkdtemp(prefix='m0probe-')).resolve()
        s.r = s.t/'project'; s.b = s.t/'bin'; s.b.mkdir()
        shutil.copytree(SRC, s.r, ignore=shutil.ignore_patterns('.git', '__pycache__'))
        s.tasks = tasks or [task()]
        (s.r/'docs/agent/tasks.json').write_text(json.dumps(s.tasks))
        for n in ('codex', 'claude'):
            (s.b/n).write_text(FAKE); (s.b/n).chmod(0o755)
        s.behave(behave or OK)
        s.env = dict(HOME=os.environ['HOME'], PATH=f"{s.b}:{os.environ['PATH']}", TMPDIR=os.environ.get('TMPDIR','/tmp'), USER=os.environ['USER'], PYTHONDONTWRITEBYTECODE='1')
        s.git('init', '-q', '-b', 'bootstrap/m0'); s.git('config', 'user.name', 'Probe'); s.git('config', 'user.email', 'p@example.invalid')
        s.git('add', '.'); s.git('commit', '-qm', 'base'); s.cmd('setup')
        if approve:
            x = s.cmd('approve', '0', tty='APPROVE M0'); assert x.returncode == 0, x.stderr
    def behave(s, code): (s.b/'behave.py').write_text(code)
    def git(s, *a): return subprocess.run(['git', *a], cwd=s.r, text=True, capture_output=True, check=True).stdout.strip()
    def argv(s, *a): return [sys.executable, 'automation/control.py', *a]
    def cmd(s, *a, tty=None, timeout=90):
        o = dict(cwd=s.r, env=s.env, text=True, capture_output=True, timeout=timeout)
        if tty is None: return subprocess.run(s.argv(*a), stdin=subprocess.DEVNULL, **o)
        m, sl = pty.openpty(); os.write(m, (tty+'\n').encode())
        try: return subprocess.run(s.argv(*a), stdin=sl, **o)
        finally: os.close(sl); os.close(m)
    def st(s): return json.loads(s.cmd('status').stdout)
    def brief(s):
        x = s.st(); return dict(milestone=x['milestone'], mode=x['mode'], jobs=[(j['id'], j['phase'], j['attempt']) for j in x['jobs']])
    def calls(s): return [' '.join(l.split()[:2]) for l in (s.b/'calls').read_text().splitlines()] if (s.b/'calls').exists() else []
    def ckpt(s, k='T1'): return json.loads((s.r/f'.git/chess-lab/workers/{k}/checkpoint.json').read_text())
    def sql(s, q):
        d = sqlite3.connect(s.r/'.git/chess-lab/queue.sqlite')
        with d: d.execute(q)
        d.close()
    def logs(s): return s.cmd('logs').stdout
OK = "reply = 'PASS' if role == 'review' else json.dumps({'files': {'src/answer': str(n)+'\\n'}})"
def task(id='T1', m=1, owner='codex', deps=(), verify=('test', '-f', 'src/answer'), scope=('src',)):
    return dict(id=id, milestone=m, owner=owner, dependencies=list(deps), scope=list(scope), acceptance='create src/answer', verify=list(verify))
def title(t): print('\n###', t, flush=True)
