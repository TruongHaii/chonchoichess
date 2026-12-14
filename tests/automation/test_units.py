"""Validators, limit parsing, sandbox rules and dependency locks."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pty
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from support import SOURCE  # noqa: F401  (adds automation/ to the path)
import processes
import providers
import sandbox
import worker


class LimitTest(unittest.TestCase):
    NOW = datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc)  # 12:00 in Asia/Ho_Chi_Minh

    def test_messages_of_supported_cli_versions(self):
        for text, seconds in (
                ("You've hit your session limit · resets 3pm (Asia/Ho_Chi_Minh)", 3 * 3600),
                ("You've hit your session limit · resets 11:30am (Asia/Ho_Chi_Minh)", 23.5 * 3600),
                ("You've hit your weekly limit · resets Dec 14, 9am (Asia/Ho_Chi_Minh)", 4 * 86400 - 3 * 3600),
                ('You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit https://chatgpt.com/settings/usage '
                 'to purchase more credits or try again at 7:17 PM.', (self.NOW.astimezone().replace(hour=19, minute=17) - self.NOW).total_seconds() % 86400),
                ('usage limit reached, try again at Dec 12th, 2026 12:00 PM (Asia/Ho_Chi_Minh)', 2 * 86400),
                ("You've hit your limit", None), ("You've hit your Opus limit", None), ('Usage limit reached', None),
                ("You’ve hit your usage limit. Try again in 3 hours 5 minutes.", 11100),
                ('{"type":"usage_limit_reached","resets_in_seconds":420}', 420), ('HTTP 429 Too Many Requests, retry-after: 30', 30),
                (f'usage_limit_reached "resets_at": {int(self.NOW.timestamp()) + 90}', 90)):
            with self.subTest(text):
                self.assertEqual(providers.limit(text, self.NOW), (True, seconds))

    def test_other_errors_are_not_limits(self):
        for text in ('connection refused', 'context window exceeded', 'diff limit is 200 KB', 'Invalid model', 'Context limit reached', 'token limit exceeded'):
            self.assertEqual(providers.limit(text), (False, None), text)

    def test_answer_parsing(self):
        good = '{"verdict":"PASS","findings":[]}'
        self.assertEqual(providers.parse(good, providers.VERDICT)['verdict'], 'PASS')
        self.assertEqual(providers.parse(f'```json\n{good}\n```', providers.VERDICT)['verdict'], 'PASS')
        for bad in ('PASS', '[]', '{"verdict":"PASS"}', '', '{"verdict":"FAILED","findings":["x"]}', '{"verdict":"FAIL","findings":[{"line":1}]}',
                    '{"verdict":"PASS","findings":[],"extra":1}'):
            with self.assertRaises(ValueError):
                providers.parse(bad, providers.VERDICT)


class EditTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tree = Path(temp.name).resolve()

    def rejected(self, name, content='x', scope=('src', '.env.example')):
        with self.subTest(name=name, content=content[:12] if content else content), self.assertRaises(worker.Candidate):
            worker.apply_files(self.tree, {name: content}, list(scope))

    def test_paths(self):
        for name in ('../x', '/etc/x', 'src/../../x', 'lib/x', '.git/config', 'src/.git/config', 'src/.gitattributes', 'src/.env', 'src/.ENV.local',
                     'src/secrets.json', 'src/id_ecdsa', 'src/x.pfx', 'src/.pypirc', 'src/a\nb', ''):
            self.rejected(name)
        for name in worker.PROTECTED + ('automation/worker.py', 'Automation/worker.py', 'tests/automation/x.py', 'docs/agent/TASKS.json'):
            self.rejected(name, scope=('automation', 'Automation', 'tests', 'docs', 'scripts', 'lab', 'AGENTS.md', 'CLAUDE.md', '.github'))
        self.rejected('apps/web/package-lock.json', scope=('apps',))
        self.rejected('apps/api/Requirements.in', scope=('apps',))
        (self.tree / 'apps/api').mkdir(parents=True)
        (self.tree / 'apps/api/requirements.in').write_text('x')
        self.rejected('apps/api/requirements.in', content=None, scope=('apps',))
        worker.apply_files(self.tree, {'apps/api/requirements.in': ''}, ['apps'])
        self.rejected('apps/web/Package-Lock.json', scope=('apps',))
        for name in ('npm-shrinkwrap.json', 'NPM-Shrinkwrap.json', '.npmrc'):
            self.rejected('apps/web/' + name, scope=('apps',))
        self.rejected('src/missing', None)
        (self.tree / 'src').mkdir()
        outside = Path(tempfile.mkdtemp(prefix='link-target-'))  # owned by this test, not the shared /tmp
        self.addCleanup(shutil.rmtree, outside, True)
        (self.tree / 'src/link').symlink_to(outside)
        self.rejected('src/link/x')
        self.assertEqual(list(outside.iterdir()), [])

    def test_credentials(self):
        a = 'a1B2c3D4e5F6g7H8i9J0'
        for secret in ('ghp_' + a * 2, 'github_pat_' + a * 2, 'sk-ant-api03-' + a * 2, 'AKIA' + 'ABCDEFGH12345678', 'AIza' + a * 2, 'xoxb-1234567890-' + a,
                       'npm_' + a * 2, 'postgres://user:hunter2pass@host/db', '-----BEGIN RSA PRIVATE KEY-----'):
            self.rejected('src/x', f'key = "{secret}"')

    def test_quoted_credentials_are_redacted(self):
        self.assertEqual(worker.redact('found ghp_' + 'a1B2c3D4e5' * 4 + ' here'), 'found [redacted] here')

    def test_nothing_is_written_when_one_edit_is_invalid(self):
        with self.assertRaises(worker.Candidate):
            worker.apply_files(self.tree, {'src/a': '1', 'src/.env': '2'}, ['src'])
        self.assertFalse((self.tree / 'src').exists())

    def test_file_and_folder_conflicts_go_back_to_the_agent(self):
        for files in ({'src/a': '1', 'src/a/b': '2'}, {'src/A': '1', 'src/a/b': '2'}):
            with self.subTest(files=files), self.assertRaises(worker.Candidate):
                worker.apply_files(self.tree, files, ['src'])
            self.assertFalse((self.tree / 'src').exists())
        worker.apply_files(self.tree, {'src/a': '1'}, ['src'])
        with self.assertRaises(worker.Candidate):
            worker.apply_files(self.tree, {'src/a/b': '2'}, ['src'])
        with self.assertRaises(worker.Candidate):
            worker.apply_files(self.tree, {'src/' + 'x' * 300: '2'}, ['src'])
        worker.apply_files(self.tree, {'src/a/b': '2', 'src/a': None}, ['src'])
        self.assertEqual((self.tree / 'src/a/b').read_text(), '2')

    def test_valid_edits(self):
        worker.apply_files(self.tree, {'src/a/b.py': 'x', '.env.example': 'PORT=1'}, ['src', '.env.example'])
        worker.apply_files(self.tree, {'src/a/b.py': None}, ['src'])
        self.assertFalse((self.tree / 'src/a/b.py').exists())


def folder_for(test):
    """A folder that is gone after the test, whatever happened in it."""
    temp = tempfile.TemporaryDirectory(prefix='lab-test-')
    test.addCleanup(temp.cleanup)
    return Path(temp.name).resolve()


@unittest.skipUnless(sandbox.supported(), 'macOS sandbox')
class SandboxTest(unittest.TestCase):
    def setUp(self):
        self.box = folder_for(self)
        for name in ('work', 'home', 'tmp'):
            (self.box / name).mkdir()

    def run_code(self, code, **options):
        status, out, err = sandbox.execute([sys.executable, '-c', code], self.box / 'work', self.box, timeout=20, **options)
        return status, out + err

    def denied(self, code, **options):
        status, output = self.run_code(code, **options)
        self.assertNotEqual(status, 0, output)
        self.assertRegex(output, 'PermissionError|Operation not permitted|not permitted')

    def test_filesystem(self):
        self.assertEqual(self.run_code("open('a','w').write('x'); open('/dev/null','w').write('x')")[0], 0)
        home = folder_for(self)  # stands in for the owner's
        (home / 'decoy').write_text('s')
        with mock.patch.dict(os.environ, HOME=str(home)):
            self.denied(f"import os; os.listdir({str(home)!r})")
            self.denied(f"open({str(home / 'decoy')!r}).read()")
        outside = folder_for(self)
        (outside / 'state').write_text('s')
        self.denied(f"open({str(outside / 'state')!r}, 'a')")
        self.denied(f"open({str(outside / 'state')!r}).read()", hidden=[outside])

    def test_home_and_hidden_folders_are_closed_by_their_own_rule(self):
        """The decoys of these tests lie in shared temporary folders, which are closed anyway. Without that rule the others still have to hold."""
        home, hidden = folder_for(self), folder_for(self)
        (home / 'decoy').write_text('s')
        (hidden / 'state').write_text('s')
        with mock.patch.object(sandbox, 'SHARED', ()), mock.patch.dict(os.environ, HOME=str(home)):
            self.denied(f"open({str(home / 'decoy')!r}).read()")
            self.denied(f"open({str(hidden / 'state')!r}).read()", hidden=[hidden])
            status, output = self.run_code(f"print(open({str(hidden / 'state')!r}).read())")
            self.assertEqual(status, 0, output)  # so the rule above is what closed it
        rule = next(line for line in sandbox.profile([self.box], hidden=[hidden]).splitlines() if line.startswith('(deny file-read-data (subpath'))
        for folder in (Path.home().resolve(), hidden):
            self.assertIn(f'(subpath "{folder}")', rule)

    def test_shared_temporary_folders_are_out_of_reach(self):
        """Other programs of the owner leave files there. Only the folder of this run is readable."""
        shared = folder_for(self)  # in the temporary folder of this user, like the box
        public = Path(tempfile.mkdtemp(prefix='lab-test-', dir='/private/tmp')).resolve()
        self.addCleanup(shutil.rmtree, public, True)
        for folder in (shared, public):
            (folder / 'export.json').write_text('private')
            for network in (False, True):
                self.denied(f"open({str(folder / 'export.json')!r}).read()", network=network)
                status, output = self.run_code(f"import os; os.listdir({str(folder)!r})", network=network)  # only a folder of this test
                self.assertNotEqual(status, 0, output)
        (self.box / 'work/own').write_text('mine')
        status, output = self.run_code("import tempfile, os; print(open('own').read(), os.path.isdir(tempfile.gettempdir()))")
        self.assertEqual((status, output.split()[:2]), (0, ['mine', 'True']), output)

    def test_network_is_loopback_only(self):
        # Connecting a datagram socket asks for the same permission and never sends anything.
        self.denied("import socket; socket.socket(socket.AF_INET, socket.SOCK_DGRAM).connect(('192.0.2.1', 443))")
        server = socket.create_server(('127.0.0.1', 0))
        threading.Thread(target=lambda: server.accept()[0].close(), daemon=True).start()
        status, output = self.run_code(f"import socket; socket.create_connection(('127.0.0.1', {server.getsockname()[1]}), 3)")
        self.assertEqual(status, 0, output)
        server.close()

    def test_local_sockets_are_denied_with_and_without_internet(self):
        folder = folder_for(self)
        server = socket.socket(socket.AF_UNIX)
        self.addCleanup(server.close)
        server.bind(str(folder / 's'))
        server.listen()
        for network in (False, True):
            self.denied(f"import socket; socket.socket(socket.AF_UNIX).connect({str(folder / 's')!r})", network=network)
        status, output = self.run_code("import socket; s = socket.socket(socket.AF_UNIX); s.bind('own'); s.listen(); socket.socket(socket.AF_UNIX).connect('own')")
        self.assertEqual(status, 0, output)

    def test_granted_folders_cannot_be_replaced(self):
        extra = folder_for(self)
        self.addCleanup(subprocess.run, ['rm', '-rf', str(extra)])
        for folder in (self.box, extra):
            for code in (f'os.rename({str(folder)!r}, {str(self.box / "tmp/moved")!r})', f'os.rename({str(folder)!r}, {str(folder) + "x"!r})', f'os.rmdir({str(folder)!r})'):
                self.denied('import os; ' + code, writable=[extra])
            self.assertTrue(folder.is_dir() and not folder.is_symlink())
        status, output = self.run_code(f"import os; os.mkdir({str(extra / 'bin')!r}); open({str(extra / 'bin/x')!r}, 'w').write('1')", writable=[extra])
        self.assertEqual(status, 0, output)

    def test_hidden_files_cannot_be_linked_cloned_or_swapped_in(self):
        hidden = folder_for(self)
        self.addCleanup(subprocess.run, ['rm', '-rf', str(hidden)])
        source = hidden / 'state'
        source.write_text('decoy')
        check = lambda call: f"if {call} != 0: raise PermissionError(os.strerror(ctypes.get_errno()))"
        for attempt in ("os.link(source, 'x')", "os.rename(source, 'x')", check("lib.clonefile(source.encode(), b'x', 0)"),
                        check("lib.copyfile(source.encode(), b'x', None, ctypes.c_uint32(1 << 24))"),
                        "open('y', 'w').close()\n" + check("lib.renamex_np(source.encode(), b'y', 2)")):
            for network in (False, True):
                with self.subTest(attempt=attempt, network=network):
                    status, output = self.run_code(f"import ctypes, os\nlib = ctypes.CDLL(None, use_errno=True); source = {str(source)!r}\n{attempt}", hidden=[hidden], network=network)
                    self.assertNotEqual(status, 0, output)
                    self.assertRegex(output, 'PermissionError')
                    self.assertFalse((self.box / 'work/x').exists())
                    self.assertEqual(source.read_text(), 'decoy')

    def test_environment_of_other_processes_is_hidden(self):
        victim = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], env={'PATH': os.environ['PATH'], 'LAB_FAKE_TOKEN': 'dummy-value'})
        self.addCleanup(victim.wait)
        self.addCleanup(victim.kill)
        code = '''
import ctypes
size, buffer = ctypes.c_size_t(1 << 20), ctypes.create_string_buffer(1 << 20)
status = ctypes.CDLL(None).sysctl((ctypes.c_int * 3)(1, 49, %d), 3, buffer, ctypes.byref(size), None, 0)
print('status', status, b'dummy-value' in buffer.raw)'''
        outside = subprocess.run([sys.executable, '-c', code % victim.pid], capture_output=True, text=True).stdout
        self.assertEqual(outside.strip(), 'status 0 True')  # the probe works, so a miss inside means something
        for network in (False, True):
            self.assertIn('status -1 False', self.run_code(code % victim.pid, network=network)[1])

    def test_terminals_outside_are_out_of_reach(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        for mode in ('os.O_RDONLY', 'os.O_WRONLY'):
            self.denied(f'import os; os.open({os.ttyname(slave)!r}, {mode} | os.O_NOCTTY)')

    def test_session_services_are_denied_by_the_profile(self):
        """Static on purpose: a probe would touch the owner's session if confinement ever broke."""
        for network in (False, True):
            rules = sandbox.profile([self.box], network=network)
            # Written out here, not taken from sandbox.BLOCKED, so dropping one from that list fails this test.
            for command in ('/bin/launchctl', '/usr/bin/osascript', '/usr/bin/open', '/usr/bin/crontab', '/usr/bin/at',
                            '/usr/bin/security', '/usr/bin/ssh', '/usr/bin/sudo'):
                self.assertIn(f'(literal "{command}")', rules.split('(deny process-exec ')[1])
            for rule in ('user-preference-read', 'user-preference-write', 'lsopen', 'job-creation', 'mach-lookup', 'appleevent-send'):
                self.assertIn(f'(deny {rule})', rules)
            self.assertNotIn('cfprefsd', rules)

    @unittest.skipUnless(os.environ.get('LAB_TEST_LAUNCHD') == '1', 'uses the login session: LAB_TEST_LAUNCHD=1')
    def test_launch_services_cannot_start_anything_outside(self):
        outside = folder_for(self) / 'escaped'
        script = self.box / 'work/run.command'
        script.write_text(f'#!/bin/sh\ntouch {outside}\n')
        script.chmod(0o755)
        status, output = self.run_code(f'''
import ctypes
path = {str(script)!r}.encode()
core = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
services = ctypes.CDLL('/System/Library/Frameworks/CoreServices.framework/CoreServices')
make = core.CFURLCreateFromFileSystemRepresentation
make.restype, make.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
services.LSOpenCFURLRef.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
print('status', services.LSOpenCFURLRef(make(None, path, len(path), False), None))''')
        self.assertIn('status -', output)
        self.assertFalse(outside.exists())

    def test_process_escape(self):
        victim = subprocess.Popen(['sleep', '30'])
        self.denied(f'import os; os.kill({victim.pid}, 9)')
        self.denied("import subprocess; subprocess.run(['/usr/bin/open', '--help'], check=True)")
        self.assertIsNone(victim.poll())
        victim.kill()
        victim.wait()

    def test_detached_child_stays_confined(self):
        outside = folder_for(self)
        child = f"open('ran', 'w').write('1'); open({str(outside / 'escape')!r}, 'w')"
        status, output = self.run_code(f"import subprocess, sys; sys.exit(subprocess.Popen([sys.executable, '-c', {child!r}], start_new_session=True).wait())")
        self.assertTrue((self.box / 'work/ran').exists(), output)
        self.assertIn('PermissionError', output)
        self.assertNotEqual(status, 0)
        self.assertFalse((outside / 'escape').exists())


class DisposableTest(unittest.TestCase):
    def setUp(self):
        self.state = folder_for(self)
        self.registry = processes.Registry(self.state / 'child.json')
        self.records = lambda: list((self.state / 'boxes').glob('*'))

    def test_folder_without_permissions_is_removed(self):
        with sandbox.disposable('lab-verify-', self.registry) as box:
            (box / 'work/deep/er').mkdir(parents=True)
            (box / 'work/deep/er/file').write_text('x')
            (box / 'work/link').symlink_to(self.state)
            if hasattr(os, 'lchflags'):
                os.lchflags(box / 'work/deep/er/file', stat.UF_IMMUTABLE)
            for name in ('work/deep/er', 'work/deep', 'work'):
                (box / name).chmod(0)
            self.assertEqual(len(self.records()), 1)
        self.assertFalse(box.exists())
        self.assertEqual(self.records(), [])
        self.assertTrue(self.state.exists())  # the link was not followed

    def test_folder_that_stays_is_reported_and_tried_again(self):
        with mock.patch.object(sandbox, 'empty', return_value=False):
            with self.assertRaisesRegex(RuntimeError, 'could not be removed'), sandbox.disposable('lab-verify-', self.registry) as box:
                pass
            self.assertEqual(sandbox.sweep(self.state), ([], [box]))
        self.assertEqual(len(self.records()), 1)
        with sandbox.disposable('lab-lock-', self.registry):  # another run does not forget the first folder
            self.assertEqual(len(self.records()), 2)
        self.assertEqual(sandbox.sweep(self.state), ([box], []))
        self.assertFalse(box.exists() or self.records())

    def test_sweep_touches_only_its_own_folders(self):
        mine = folder_for(self)
        (self.state / 'boxes').mkdir()
        (self.state / 'boxes' / mine.name).write_text(str(mine))
        (self.state / 'boxes/lab-verify-x').write_text(str(mine))
        self.assertEqual(sandbox.sweep(self.state), ([], []))
        self.assertTrue(mine.exists())


class AvailableTest(unittest.TestCase):
    """PATH holds the stand-ins and system tools only, so a real CLI can never be reached."""

    def test_missing_or_broken_cli_is_unavailable(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, PATH=f'{temp}:/usr/bin:/bin'):
            for script in (None, '#!/nonexistent/interpreter\n', '#!/bin/sh\necho garbage\n', '#!/bin/sh\necho []\n'):
                for name in providers.PROVIDERS:
                    with self.subTest(script=script, name=name):
                        if script:
                            (Path(temp) / name).write_text(script)
                            (Path(temp) / name).chmod(0o755)
                        self.assertFalse(providers.available(name, temp))
                        registry = mock.Mock()
                        providers.available(name, temp, registry)
                        self.assertTrue(registry.set.called)  # a crash during the probe leaves a record
                        with self.assertRaises(providers.Quota):  # the error that makes the counterpart take over
                            providers.invoke(name, temp, 'prompt', {})


class RuntimeRootTest(unittest.TestCase):
    def test_interpreter_under_home_does_not_open_home(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve() / 'home'
            for folder, opened in (('bin', False), ('.nvm/v1/bin', True)):
                node = home / folder / 'node'
                node.parent.mkdir(parents=True)
                node.write_text('')
                node.chmod(0o755)
                with mock.patch.dict(os.environ, HOME=str(home), PATH=str(node.parent)):
                    roots = sandbox.runtime_roots()
                self.assertNotIn(home, roots)
                self.assertEqual(node.parents[1] in roots, opened)


    def test_linked_browser_cache_does_not_open_home(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp).resolve() / 'home'
            (home / 'Library/Caches').mkdir(parents=True)
            (home / 'private').mkdir()
            cache = home / 'Library/Caches/ms-playwright'
            for target in (home, home / 'private'):
                cache.symlink_to(target)
                with mock.patch.dict(os.environ, HOME=str(home)):
                    self.assertFalse({home, target, cache} & sandbox.runtime_roots())
                cache.unlink()
            cache.mkdir()
            with mock.patch.dict(os.environ, HOME=str(home)):
                self.assertIn(cache, sandbox.runtime_roots())


class SkipTest(unittest.TestCase):
    def test_skips_are_named_by_their_test_also_with_a_docstring(self):
        import control
        output = ('test_plain (test_x.A.test_plain) ... skipped \'launchd\'\n'
                  'test_described (test_x.A.test_described)\nRuns the real service. ... skipped \'opt-in\'\n'
                  'test_ok (test_x.A.test_ok) ... ok\n')
        self.assertEqual(control.outcome(0, output)['skipped'], ['test_plain (test_x.A.test_plain)', 'test_described (test_x.A.test_described)'])


class PlainFileTest(unittest.TestCase):
    def setUp(self):
        self.temp = folder_for(self)
        self.addCleanup(subprocess.run, ['rm', '-rf', str(self.temp)])
        self.box, self.outside = self.temp / 'box', self.temp / 'outside'
        (self.box / 'work/apps').mkdir(parents=True)
        self.outside.mkdir()
        (self.outside / 'lock').write_text('secret')

    def test_plain_file_is_read(self):
        (self.box / 'work/apps/lock').write_text('ok')
        self.assertEqual(sandbox.read_plain(self.box, 'apps/lock'), 'ok')

    def test_links_and_pipes_are_refused_at_every_level(self):
        lock = self.box / 'work/apps/lock'
        for make in (lambda: lock.symlink_to(self.outside / 'lock'), lambda: os.link(self.outside / 'lock', lock), lambda: os.mkfifo(lock)):
            make()
            with self.assertRaises((OSError, RuntimeError)):
                sandbox.read_plain(self.box, 'apps/lock')
            lock.unlink()
        lock.parent.rmdir()
        lock.parent.symlink_to(self.outside)
        with self.assertRaises(OSError):
            sandbox.read_plain(self.box, 'apps/lock')

    def test_replaced_folder_never_enters_a_profile(self):
        link = self.temp / 'link'
        link.symlink_to(self.outside)
        for arguments in (([link],), ([self.box], [link])):
            with self.assertRaises(RuntimeError):
                sandbox.profile(*arguments)
        with self.assertRaises(RuntimeError):
            sandbox.read_plain(link, 'lock')


class ProcessTest(unittest.TestCase):
    def test_timeout_stops_the_whole_tree(self):
        with tempfile.TemporaryDirectory() as temp:
            mark = Path(temp) / 'pid'
            code = f"import subprocess,time; p=subprocess.Popen(['sleep','60'],start_new_session=True); open({str(mark)!r},'w').write(str(p.pid)); time.sleep(60)"
            with self.assertRaises(subprocess.TimeoutExpired):
                processes.run([sys.executable, '-c', code], temp, timeout=2)
            self.assertEqual(processes.started(int(mark.read_text())), '')

    def test_daemon_that_left_the_folder_is_stopped(self):
        with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory() as elsewhere:
            mark = Path(temp).resolve() / 'pid'
            fast = (f"import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], cwd={elsewhere!r}, start_new_session=True, "
                    f"stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); open({str(mark)!r}, 'w').write(str(p.pid))")
            self.assertEqual(processes.run([sys.executable, '-c', fast], temp)[0], 0)
            self.assertEqual(processes.started(int(mark.read_text())), '')
            middle = f"import subprocess, time; p = subprocess.Popen(['sleep', '60'], cwd={elsewhere!r}, start_new_session=True); open({str(mark)!r}, 'w').write(str(p.pid)); time.sleep(.6)"
            outer = f"import subprocess, sys; subprocess.Popen([sys.executable, '-c', {middle!r}], cwd={elsewhere!r}, start_new_session=True).wait()"
            bystander = subprocess.Popen(['sleep', '60'])
            self.assertEqual(processes.run([sys.executable, '-c', outer], temp)[0], 0)
            self.assertEqual(processes.started(int(mark.read_text())), '')
            self.assertIsNone(bystander.poll())
            bystander.kill()
            bystander.wait()

    def test_background_children_of_a_normal_exit_are_stopped(self):
        """Each safeguard alone: the process group, the marker in the environment and the working folder."""
        python = [sys.executable, '-c', 'import time; time.sleep(60)']
        for child, detached, by_folder in ((['sleep', '60'], False, False), (python, True, False), (['sleep', '60'], True, True)):
            with self.subTest(child=child[0], detached=detached), tempfile.TemporaryDirectory() as temp:
                mark = Path(temp).resolve() / 'pid'
                code = f"import subprocess; p=subprocess.Popen({child!r},start_new_session={detached}); open({str(mark)!r},'w').write(str(p.pid))"
                self.assertEqual(processes.run([sys.executable, '-c', code], mark.parent)[0], 0)
                if by_folder:  # macOS hides the environment of its own programs, so this one can outlive a short run
                    processes.kill_inside(mark.parent)
                self.assertEqual(processes.started(int(mark.read_text())), '')

    def test_outer_run_finds_the_children_of_an_inner_one(self):
        """The live check starts its own runs. After a hard kill only the record of the outer run is left."""
        folder = folder_for(self)
        marker = 'outer' + os.urandom(8).hex()  # another run of these tests must not find this one
        inner = f"import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True, cwd={str(folder)!r}); open({str(folder / 'pid')!r}, 'w').write(str(p.pid)); import time; time.sleep(60)"
        outer = f"import sys; sys.path.insert(0, {str(SOURCE / 'automation')!r}); import processes; processes.run([sys.executable, '-c', {inner!r}], {str(folder)!r})"
        begin = time.time()
        owner = subprocess.Popen([sys.executable, '-c', outer], env={**os.environ, 'LAB_RUN': marker})
        try:
            while not ((folder / 'pid').exists() and (folder / 'pid').read_text()):
                self.assertLess(time.time() - begin, 20)
                time.sleep(.05)
            owner.kill()
            owner.wait()
            child = int((folder / 'pid').read_text())
            self.assertNotEqual(processes.started(child), '')
            (folder / 'child.json').write_text(json.dumps(dict(marker=marker, since=begin, seen={})))
            self.assertTrue(processes.Registry(folder / 'child.json').reap())
            self.assertEqual(processes.started(child), '')
        finally:
            processes.kill(processes.marked(marker, begin))

    def test_long_output_keeps_its_end(self):
        with tempfile.TemporaryDirectory() as temp:
            code, out, err = processes.run([sys.executable, '-c', "import sys; print('x'*3_000_000+'END'); sys.stderr.write('y'*100_000+'LIMIT')"], temp)
        self.assertTrue(out.endswith('END\n') and err.endswith('LIMIT'))

    def test_cleanup_only_looks_at_processes_younger_than_the_run(self):
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], env={'PATH': os.environ['PATH'], 'LAB_RUN': 'older'})
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.wait_for(lambda: child.pid in processes.marked('older', time.time()))
        self.assertEqual(processes.marked('older', time.time() + 60), [])
        self.assertEqual(processes.marked('olde', time.time()), [])  # the whole value has to match

    def test_a_marker_in_the_arguments_is_not_enough(self):
        marker = 'arg' + os.urandom(6).hex()
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)', f'LAB_RUN={marker}', 'x'], env={'PATH': os.environ['PATH']})
        self.addCleanup(child.wait)
        self.addCleanup(child.kill)
        self.wait_for(lambda: child.pid in processes.recent(time.time()))
        time.sleep(.3)
        self.assertNotIn(child.pid, processes.marked(marker, time.time() - 30))

    def wait_for(self, condition):
        for _ in range(50):
            if condition():
                return
            time.sleep(.1)
        self.fail('condition never held')

    def test_watch_ignores_the_family_of_a_reused_pid(self):
        leader = subprocess.Popen(['sleep', '60'], start_new_session=True)
        self.addCleanup(leader.wait)
        self.addCleanup(leader.kill)
        watch = processes.Watch(leader.pid)
        watch.start_time = 'Thu Jan  1 00:00:00 1970'
        watch.sample()
        self.assertEqual(watch.seen, {})

    def test_cut_text_starts_at_a_word(self):
        self.assertEqual(processes.end('aaa bbb ccc', 6), 'ccc')
        self.assertEqual(processes.end('short', 10), 'short')
        self.assertEqual(processes.end('x' * 900, 600), 'x' * 600)

    def test_reaper_ignores_reused_pid(self):
        marker = os.urandom(16).hex()  # no process on this machine carries it
        old = 'Thu Jan  1 00:00:00 1970'
        # A live group whose leader has gone, as a reused group ID after a reboot would look.
        leader = subprocess.Popen(['sh', '-c', 'sleep 60 & echo $!'], stdout=subprocess.PIPE, text=True, start_new_session=True)
        member = int(leader.stdout.readline())
        leader.stdout.close()
        leader.wait()
        born = processes.started(member)
        self.addCleanup(lambda: processes.started(member) == born and processes.kill([member]))
        with tempfile.TemporaryDirectory() as temp:
            registry = processes.Registry(Path(temp) / 'child.json')
            for record in ({'pid': os.getpid(), 'started': old}, {'pid': leader.pid, 'started': old}, {'marker': marker, 'seen': {str(leader.pid): old, str(member): old}}):
                registry.path.write_text(json.dumps(record))
                self.assertFalse(registry.reap())
                self.assertNotEqual(processes.started(member), '')
            registry.set(marker, {member: processes.started(member)})
            self.assertTrue(registry.reap())
            self.assertFalse(registry.path.exists())
            for _ in range(50):
                if not processes.started(member):
                    break
                time.sleep(.1)
            self.assertEqual(processes.started(member), '')


@unittest.skipUnless(os.environ.get('LAB_TEST_NETWORK') == '1' and sandbox.supported(), 'needs network: LAB_TEST_NETWORK=1 ./lab test')
class DependencyTest(unittest.TestCase):
    def test_locks_are_generated_and_installed_offline_for_tests(self):
        with tempfile.TemporaryDirectory() as temp:
            root, cache = (Path(temp) / 'r').resolve(), (Path(temp) / 'c').resolve()
            (root / 'apps/api').mkdir(parents=True)
            (root / 'apps/web').mkdir(parents=True)
            (root / 'apps/api/requirements.in').write_text('pytest==8.4.2\n')
            (root / 'apps/api/test_it.py').write_text('def test_it(): pass\n')
            (root / 'apps/web/package.json').write_text('{"name":"x","version":"1.0.0","dependencies":{"chess.js":"1.4.0"},"scripts":{"test":"node -e \\"require(\'chess.js\')\\""}}')
            for kind in ('python', 'npm'):
                sandbox.generate_lock(kind, root, cache, [root])
            self.assertIn('--hash=sha256', (root / 'apps/api/requirements.lock').read_text())
            git = lambda *a: subprocess.run(['git', '-c', 'user.name=T', '-c', 'user.email=t@example.invalid', *a], cwd=root, check=True, capture_output=True)
            git('init', '-q')
            git('add', '.')
            git('commit', '-qm', 'x')
            for command, kind in ((['python3', '-m', 'pytest', '-q', 'apps/api/test_it.py'], 'python'), (['npm', '--prefix', 'apps/web', 'run', 'test'], 'npm')):
                code, output = sandbox.verify(root, 'HEAD', command, [kind], cache, [root])
                self.assertEqual(code, 0, output)


if __name__ == '__main__':
    unittest.main()
