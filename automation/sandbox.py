"""Disposable, sandboxed environment for agent-written code and its dependencies."""
import contextlib
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from processes import kill_inside, run

PIP_TOOLS = ('pip==25.3', 'pip-tools==7.5.2')  # pip-tools uses pip internals, so both are pinned
LOCKS = {'python': ('apps/api/requirements.in', 'apps/api/requirements.lock'),
         'npm': ('apps/web/package.json', 'apps/web/package-lock.json')}
BLOCKED = ('/bin/launchctl', '/usr/bin/osascript', '/usr/bin/open', '/usr/bin/crontab', '/usr/bin/at',
           '/usr/bin/security', '/usr/bin/ssh', '/usr/bin/sudo')


def supported():
    return sys.platform == 'darwin' and os.path.exists('/usr/bin/sandbox-exec')


def _quote(path):
    return '"' + str(path).replace('\\', '\\\\').replace('"', '\\"') + '"'


def runtime_roots():
    """Interpreter installs that may live under the hidden home directory."""
    roots = {Path(sys.base_prefix).resolve(), Path.home() / 'Library/Caches/ms-playwright'}
    node = shutil.which('node')
    if node:
        roots.add(Path(node).resolve().parents[1])
    return roots


def profile(writable, readable=(), hidden=(), network=False):
    """Home, coordinator state and the keychain are unreachable. Writes stay in `writable`."""
    paths = lambda items: ' '.join(f'(subpath {_quote(Path(p).resolve())})' for p in items)
    rules = ['(version 1)', '(allow default)',
             '(deny file-write*)', f'(allow file-write* {paths(writable)} (subpath "/dev"))',
             f'(deny file-read-data {paths([Path.home(), *hidden])})',
             f'(allow file-read-data {paths([*writable, *readable, *runtime_roots()])})',
             '(deny signal)', '(allow signal (target same-sandbox))', '(deny appleevent-send)',
             '(deny mach-lookup (global-name "com.apple.SecurityServer") (global-name "com.apple.securityd.xpc"))',
             '(deny process-exec ' + ' '.join(f'(literal {_quote(p)})' for p in BLOCKED) + ')']
    if not network:
        rules += ['(deny network*)', '(allow network-bind (local ip "localhost:*"))',
                  '(allow network-inbound (local ip "localhost:*"))', '(allow network-outbound (remote ip "localhost:*"))']
    return '\n'.join(rules)


def execute(argv, cwd, box, readable=(), hidden=(), network=False, timeout=900, env=None, registry=None, writable=()):
    clean = dict(HOME=str(box / 'home'), TMPDIR=str(box / 'tmp'), LANG='en_US.UTF-8', CI='1',
                 PYTHONDONTWRITEBYTECODE='1', **{'PATH': os.environ['PATH'], **(env or {})})
    if supported():
        argv = ['/usr/bin/sandbox-exec', '-p', profile([box, *writable], readable, hidden, network), *argv]
    elif os.environ.get('LAB_ALLOW_UNSANDBOXED') != '1':
        raise OSError('No sandbox on this platform. Set LAB_ALLOW_UNSANDBOXED=1 only on a disposable machine')
    return run(argv, cwd, timeout=timeout, env=clean, registry=registry)


@contextlib.contextmanager
def workspace(tree, sha):
    """Export one commit without Git metadata. Files left by tests vanish with it."""
    box = Path(tempfile.mkdtemp(prefix='lab-verify-')).resolve()
    try:
        for name in ('work', 'home', 'tmp'):
            (box / name).mkdir()
        archive = subprocess.Popen(['git', 'archive', sha], cwd=tree, stdout=subprocess.PIPE)
        subprocess.run(['tar', '-x', '-C', str(box / 'work')], stdin=archive.stdout, check=True)
        archive.stdout.close()
        if archive.wait():
            raise RuntimeError('candidate export failed')
        yield box
    finally:
        kill_inside(box)
        shutil.rmtree(box, ignore_errors=True)


def _step(argv, box, cache, registry):
    """Dependency installation: network on, still no home, state or keychain access."""
    code, out, err = execute(argv, box / 'work', box, network=True, timeout=900, registry=registry, writable=[cache],
                             env=dict(npm_config_cache=str(cache / 'npm'), PIP_CACHE_DIR=str(cache / 'pip'),
                                      npm_config_update_notifier='false'))
    if code:
        raise RuntimeError('dependency step failed: ' + (out + err)[-1500:])


def _venv(cache, key, install, registry, box):
    target = cache / 'venv' / key
    if not (target / '.complete').exists():
        shutil.rmtree(target, ignore_errors=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        _step([sys.executable, '-m', 'venv', str(target)], box, cache, registry)
        _step([str(target / 'bin/python'), '-m', 'pip', 'install', '-q', '--disable-pip-version-check', *install], box, cache, registry)
        (target / '.complete').touch()
    return target


def prepare(kinds, box, cache, registry=None):
    """Install exactly what the committed lock files name. Returns (PATH entries, readable roots)."""
    entries, readable = [], []
    cache.mkdir(parents=True, exist_ok=True)
    for kind in kinds:
        lock = box / 'work' / LOCKS[kind][1]
        if not lock.exists():
            raise RuntimeError(f'{LOCKS[kind][1]} is missing')
        if kind == 'python':
            key = hashlib.sha256(lock.read_bytes() + sys.version.encode()).hexdigest()[:20]
            venv = _venv(cache, key, ['--require-hashes', '-r', str(lock)], registry, box)
            entries.append(str(venv / 'bin'))
            readable.append(venv)
        else:
            _step(['npm', 'ci', '--ignore-scripts', '--no-audit', '--no-fund', '--prefix', str(lock.parent)], box, cache, registry)
    return entries, readable


def generate_lock(kind, tree, cache, registry=None):
    """Resolve the declared dependencies. Agents declare them and never write lock files."""
    source, lock = LOCKS[kind]
    if not (tree / source).exists():
        raise RuntimeError(f'{source} is required to generate {lock}')
    cache.mkdir(parents=True, exist_ok=True)
    box = Path(tempfile.mkdtemp(prefix='lab-lock-')).resolve()
    try:
        for name in ('work', 'home', 'tmp'):
            (box / name).mkdir()
        for name in (source, lock):
            if (tree / name).exists():
                (box / 'work' / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tree / name, box / 'work' / name)
        if kind == 'python':
            tools = _venv(cache, 'tools-' + hashlib.sha256((' '.join(PIP_TOOLS) + sys.version).encode()).hexdigest()[:12], PIP_TOOLS, registry, box)
            _step([str(tools / 'bin/pip-compile'), '-q', '--generate-hashes', '--allow-unsafe', '--strip-extras',
                   '--no-emit-index-url', '-o', lock, source], box, cache, registry)
        else:
            _step(['npm', 'install', '--package-lock-only', '--ignore-scripts', '--no-audit', '--no-fund',
                   '--prefix', str((box / 'work' / source).parent)], box, cache, registry)
        shutil.copy2(box / 'work' / lock, tree / lock)
    finally:
        shutil.rmtree(box, ignore_errors=True)


def verify(tree, sha, command, kinds, cache, hidden, registry=None, network=False, timeout=900):
    """Run one verification argv on an exact commit. Returns (exit code, output)."""
    with workspace(tree, sha) as box:
        entries, readable = prepare(kinds, box, cache, registry)
        code, out, err = execute(command, box / 'work', box, readable, hidden, network, timeout, registry=registry,
                                 env={'PATH': os.pathsep.join([*entries, os.environ['PATH']])} if entries else None)
        return code, out + err
