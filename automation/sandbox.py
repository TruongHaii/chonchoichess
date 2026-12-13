"""Disposable, sandboxed environment for agent-written code and its dependencies."""
import contextlib
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid

from processes import end, kill_inside, run

PIP_TOOLS = ('pip==25.3', 'pip-tools==7.5.2')  # pip-tools uses pip internals, so both are pinned
LOCKS = {'python': ('apps/api/requirements.in', 'apps/api/requirements.lock'),
         'npm': ('apps/web/package.json', 'apps/web/package-lock.json')}
BLOCKED = ('/bin/launchctl', '/usr/bin/osascript', '/usr/bin/open', '/usr/bin/crontab', '/usr/bin/at',
           '/usr/bin/security', '/usr/bin/ssh', '/usr/bin/sudo')


# System services that interpreters, resolvers and the test browser need. All others are denied, which
# covers launchd, LaunchServices, the keychain and the pasteboard.
SERVICES = ('com.apple.system.opendirectoryd.libinfo', 'com.apple.system.opendirectoryd.membership', 'com.apple.system.notification_center',
            'com.apple.system.logger', 'com.apple.logd', 'com.apple.diagnosticd', 'com.apple.SystemConfiguration.configd',
            'com.apple.SystemConfiguration.DNSConfiguration', 'com.apple.trustd', 'com.apple.trustd.agent', 'com.apple.dnssd.service',
            'com.apple.networkd', 'com.apple.nehelper', 'com.apple.fonts',
            'com.apple.FontObjectsServer', 'com.apple.system.DirectoryService.libinfo_v1', 'com.apple.bsd.dirhelper', 'com.apple.PowerManagement.control')


DEVICES = ('null', 'zero', 'random', 'urandom', 'dtracehelper', 'ptmx', 'stdout', 'stderr', 'autofs_nowait')


def supported():
    return sys.platform == 'darwin' and os.path.exists('/usr/bin/sandbox-exec')


def _quote(path):
    return '"' + str(path).replace('\\', '\\\\').replace('"', '\\"') + '"'


# Folders where other programs of the owner leave files. The folder of the run lies in one of them and is allowed again.
SHARED = ('/private/tmp', '/private/var/tmp', '/private/var/folders', '/Users/Shared', '/Volumes')


def runtime_roots():
    """Interpreter installs that may live under the hidden home directory."""
    roots, cache = {Path(sys.base_prefix).resolve()}, Path.home().resolve() / 'Library/Caches/ms-playwright'
    if cache.resolve() == cache:  # a link could point at anything private
        roots.add(cache)
    node = shutil.which('node')
    if node:
        roots.add(Path(node).resolve().parents[1])
    # An interpreter straight under the home folder (~/bin/node) must not open all of it.
    return {root for root in roots if not Path.home().resolve().is_relative_to(root)}


def unmoved(path):
    """Refuse a folder that sandboxed code replaced. Following a link here would grant access to its target."""
    path = Path(path)
    if path.is_symlink() or not path.is_dir() or path.resolve() != path:
        raise RuntimeError(f'{path.name} is not the folder that was created')
    return path


def profile(writable, readable=(), hidden=(), network=False):
    """Home, coordinator state and the keychain are unreachable. Writes stay in `writable`."""
    paths = lambda items: ' '.join(f'(subpath {_quote(p)})' for p in items)
    writable, readable = [unmoved(p) for p in writable], [unmoved(p) for p in readable]
    # The contents are writable but not the folder itself, so it cannot be swapped for a link.
    inside = ' '.join(f'(require-all (subpath {_quote(p)}) (require-not (literal {_quote(p)})))' for p in writable)
    rules = ['(version 1)', '(allow default)',
             '(deny file-write*)', f'(allow file-write* {inside})',
             # Device nodes by name. Other terminals belong to the owner, who types approvals there.
             '(allow file-write* (subpath "/dev/fd") ' + ' '.join(f'(literal "/dev/{name}")' for name in DEVICES) + ')',
             '(deny file-read-data (regex #"^/dev/tty"))', '(allow pseudo-tty)',
             '(allow file-read-data file-read-metadata file-write-data file-write-mode file-write-owner file-ioctl '
             '(require-all (regex #"^/dev/ttys[0-9]+") (extension "com.apple.sandbox.pty")))',
             # Arguments and environment of processes outside, which can hold the owner's tokens.
             '(deny process-info*)', '(allow process-info* (target same-sandbox))',
             '(deny sysctl-read (sysctl-name-prefix "kern.procargs"))',
             f'(deny file-read-data {paths(Path(p).resolve() for p in [Path.home(), *SHARED, *hidden])})',
             f'(allow file-read-data {paths([*writable, *readable, *(Path(p).resolve() for p in runtime_roots())])})',
             '(deny signal)', '(allow signal (target same-sandbox))', '(deny appleevent-send)',
             '(deny lsopen)', '(deny job-creation)', '(deny user-preference-read)', '(deny user-preference-write)', '(deny mach-lookup)',
             '(allow mach-lookup ' + ' '.join(f'(global-name "{name}")' for name in SERVICES) + ')',
             # Chromium's own processes find each other under this prefix.
             '(allow mach-lookup (global-name-regex #"^org\\.chromium\\."))', '(allow mach-register)',
             '(deny process-exec ' + ' '.join(f'(literal {_quote(p)})' for p in BLOCKED) + ')']
    if network:
        # Internet, but no local sockets: tmux, Docker or an SSH agent would act outside the sandbox.
        rules += ['(deny network* (local unix-socket))', '(deny network* (remote unix-socket))',
                  '(allow network-outbound (literal "/private/var/run/mDNSResponder"))']
    else:
        rules += ['(deny network*)', '(allow network-bind (local ip "localhost:*"))',
                  '(allow network-inbound (local ip "localhost:*"))', '(allow network-outbound (remote ip "localhost:*"))']
    rules.append(f'(allow network* (subpath {_quote(writable[0])}))')
    return '\n'.join(rules)


def execute(argv, cwd, box, readable=(), hidden=(), network=False, timeout=900, env=None, registry=None, writable=()):
    clean = dict(HOME=str(box / 'home'), TMPDIR=str(box / 'tmp'), LANG='en_US.UTF-8', CI='1',
                 PYTHONDONTWRITEBYTECODE='1', **{'PATH': os.environ['PATH'], **(env or {})})
    if supported():
        argv = ['/usr/bin/sandbox-exec', '-p', profile([box, *writable], readable, hidden, network), *argv]
    elif os.environ.get('LAB_ALLOW_UNSANDBOXED') != '1':
        raise OSError('No sandbox on this platform. Set LAB_ALLOW_UNSANDBOXED=1 only on a disposable machine')
    return run(argv, cwd, timeout=timeout, env=clean, registry=registry)


BOXES = ('lab-verify-', 'lab-lock-', 'lab-live-')


@contextlib.contextmanager
def disposable(prefix, registry=None):
    """A private folder that vanishes with the processes in it. It is recorded first, so `sweep` can do that after a crash."""
    box = Path(tempfile.gettempdir()).resolve() / (prefix + uuid.uuid4().hex[:12])
    record = registry and registry.path.with_name('boxes') / box.name
    if record:
        record.parent.mkdir(mode=0o700, exist_ok=True)
        record.write_text(str(box))
    try:
        box.mkdir(mode=0o700)
        for name in ('work', 'home', 'tmp'):
            (box / name).mkdir()
        yield box
    finally:
        if not empty(box):
            raise RuntimeError(f'The sandbox folder {box} could not be removed')  # its record stays for the next run
        if record:
            record.unlink(missing_ok=True)


def empty(box):
    """Stop what works in a folder and remove it. Returns whether it is gone."""
    if box.is_dir():
        kill_inside(box)
        shutil.rmtree(box, ignore_errors=True)
    if box.is_dir():  # the code in it took permissions away or locked files
        _unlock(box)
        shutil.rmtree(box, ignore_errors=True)
    return not box.exists()


def _unlock(box):
    """Give the owner back the right to delete. Links are never followed."""
    def free(path):
        with contextlib.suppress(OSError):
            if hasattr(os, 'lchflags'):
                os.lchflags(path, 0)
            if path.is_dir() and not path.is_symlink():
                path.chmod(0o700)
    free(box)
    for folder, names, files in os.walk(box):  # a folder is freed before the walk enters it
        for name in (*names, *files):
            free(Path(folder) / name)


def sweep(state):
    """Remove the folders that interrupted runs left, and stop what still works in them. Returns (removed, still there)."""
    gone, stuck = [], []
    for record in sorted((Path(state) / 'boxes').glob('*')):
        box = Path(record.read_text() or record.name)
        ours = box.is_absolute() and box.name == record.name and box.name.startswith(BOXES) and not box.is_symlink()
        if ours and box.is_dir():
            (gone if empty(box) else stuck).append(box)
        if not ours or box not in stuck:
            record.unlink()
    return gone, stuck


@contextlib.contextmanager
def workspace(tree, sha, registry=None):
    """Export one commit without Git metadata. Files left by tests vanish with it."""
    with disposable('lab-verify-', registry) as box:
        archive = subprocess.Popen(['git', 'archive', sha], cwd=tree, stdout=subprocess.PIPE)
        subprocess.run(['tar', '-x', '-C', str(box / 'work')], stdin=archive.stdout, check=True)
        archive.stdout.close()
        if archive.wait():
            raise RuntimeError('candidate export failed')
        yield box


def _step(argv, box, hidden, registry, writable=(), readable=()):
    """Dependency installation: internet on, still no home, coordinator state or keychain access."""
    code, out, err = execute(argv, box / 'work', box, readable, hidden, True, 900, registry=registry, writable=writable,
                             env=dict(npm_config_cache=str(box / 'npm'), npm_config_update_notifier='false', PIP_NO_CACHE_DIR='1'))
    if code:
        raise RuntimeError('dependency step failed: ' + end(out + err, 1500))


def _venv(cache, key, install, registry, box, hidden):
    """Build one environment. Only its own build can write to it, and later steps read it."""
    target = Path(cache).resolve() / 'venv' / key
    done = target.with_name(key + '.complete')  # outside the folder that build code can write to
    if not done.exists():
        if target.is_symlink():
            target.unlink()
        shutil.rmtree(target, ignore_errors=True)
        target.mkdir(parents=True)
        _step([sys.executable, '-m', 'venv', str(target)], box, hidden, registry, [target])
        _step([str(target / 'bin/python'), '-m', 'pip', 'install', '-q', '--disable-pip-version-check', *install], box, hidden, registry, [target])
        unmoved(target)
        done.touch()
    return unmoved(target)


def prepare(kinds, box, cache, hidden, registry=None):
    """Install exactly what the committed lock files name. Returns (PATH entries, readable roots)."""
    entries, readable = [], []
    for kind in kinds:
        lock = box / 'work' / LOCKS[kind][1]
        if not lock.exists():
            raise RuntimeError(f'{LOCKS[kind][1]} is missing')
        if kind == 'python':
            key = hashlib.sha256(read_plain(box, LOCKS[kind][1]).encode() + sys.version.encode()).hexdigest()[:20]
            venv = _venv(cache, key, ['--require-hashes', '-r', str(lock)], registry, box, hidden)
            entries.append(str(venv / 'bin'))
            readable.append(venv)
        else:
            _step(['npm', 'ci', '--ignore-scripts', '--no-audit', '--no-fund', '--prefix', str(lock.parent)], box, hidden, registry)
    return entries, readable


def read_plain(box, name, limit=5_000_000):
    """Read box/work/name, made by sandboxed code, without following a link at any level."""
    folder = os.open(unmoved(box), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        *parents, last = ('work', *Path(name).parts)
        for part in parents:
            inner = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
            os.close(folder)
            folder = inner
        # O_NONBLOCK: opening a pipe left here must not hang the coordinator.
        file = os.open(last, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
    finally:
        os.close(folder)
    with os.fdopen(file, 'rb') as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > limit:
            raise RuntimeError(f'{name} is not a plain file of acceptable size')
        return file.read().decode()


def generate_lock(kind, tree, cache, hidden=(), registry=None):
    """Resolve the declared dependencies. Agents declare them and never write lock files."""
    source, lock = LOCKS[kind]
    if not (tree / source).exists():
        raise RuntimeError(f'{source} is required to generate {lock}')
    with disposable('lab-lock-', registry) as box:
        for name in (source, lock):
            if (tree / name).exists():
                (box / 'work' / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(tree / name, box / 'work' / name)
        if kind == 'python':
            tools = _venv(cache, 'tools-' + hashlib.sha256((' '.join(PIP_TOOLS) + sys.version).encode()).hexdigest()[:12], PIP_TOOLS, registry, box, hidden)
            _step([str(tools / 'bin/pip-compile'), '-q', '--generate-hashes', '--allow-unsafe', '--strip-extras',
                   '--no-emit-index-url', '-o', lock, source], box, hidden, registry, readable=[tools])
        else:
            _step(['npm', 'install', '--package-lock-only', '--ignore-scripts', '--no-audit', '--no-fund',
                   '--prefix', str((box / 'work' / source).parent)], box, hidden, registry)
        kill_inside(box)
        try:
            text = read_plain(box, lock)
        except OSError as error:
            raise RuntimeError(f'{lock} could not be read: {type(error).__name__}') from error
        (tree / lock).write_text(text)
        return text


def verify(tree, sha, command, kinds, cache, hidden, registry=None, network=False, timeout=900):
    """Run one verification argv on an exact commit. Returns (exit code, output)."""
    with workspace(tree, sha, registry) as box:
        entries, readable = prepare(kinds, box, cache, hidden, registry)
        code, out, err = execute(command, box / 'work', box, readable, hidden, network, timeout, registry=registry,
                                 env={'PATH': os.pathsep.join([*entries, os.environ['PATH']])} if entries else None)
        return code, out + err
