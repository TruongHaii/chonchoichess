import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from support import Project

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'automation'))
import launch_agent


class ServiceTest(Project):
    def agent(self, operation):
        return subprocess.run([sys.executable, 'automation/launch_agent.py', operation], cwd=self.root, env=self.env, capture_output=True, text=True)

    def test_configuration_runs_only_the_service_tick(self):
        self.make()
        config = plistlib.loads(subprocess.check_output([sys.executable, 'automation/launch_agent.py', 'print'], cwd=self.root, env=self.env))
        self.assertEqual(config['ProgramArguments'], [str(self.root / 'lab'), 'service'])
        self.assertEqual(set(config['EnvironmentVariables']), {'PATH', 'LAB_SERVICE_RUN'})
        self.assertTrue(config['StandardErrorPath'].endswith('chess-lab/service.log'))

    def test_protected_folders_are_refused(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, HOME=temp):
            home = Path(temp)
            (home / 'Documents').mkdir()
            (home / 'link').symlink_to(home / 'Documents')
            for name, refused in (('Documents/x', True), ('Library/Mobile Documents/x', True), ('link/x', True), ('Developer/x', False)):
                self.assertEqual(bool(launch_agent.blocked(home / name)), refused, name)

    @unittest.skipUnless(sys.platform == 'darwin', 'launchd')
    def test_install_leaves_a_job_it_did_not_start(self):
        self.make()
        home, log = self.root.parent / 'home', self.bin / 'launchctl-calls'
        self.env.update(HOME=str(home), LAB_SERVICE_LABEL='local.chess-position-lab.test-stub')
        # `print` finds the label, loaded from somewhere else.
        (self.bin / 'launchctl').write_text(f'#!/bin/sh\necho "$1" >> {log}\ntest "$1" = print\n')
        (self.bin / 'launchctl').chmod(0o755)
        result = self.agent('install')
        self.assertIn('already loaded', result.stderr)
        self.assertEqual(log.read_text().split(), ['print'])
        self.assertFalse((home / 'Library/LaunchAgents').exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'launchd')
    def test_failed_load_removes_only_its_own_file(self):
        self.make()
        home, log = self.root.parent / 'home', self.bin / 'launchctl-calls'
        self.env.update(HOME=str(home), LAB_SERVICE_LABEL='local.chess-position-lab.test-stub')
        # Nothing is loaded at the check, then another installer is faster and this bootstrap fails.
        (self.bin / 'launchctl').write_text(f'#!/bin/sh\necho "$1" >> {log}\nexit 5\n')
        (self.bin / 'launchctl').chmod(0o755)
        result = self.agent('install')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(log.read_text().split(), ['print', 'bootstrap'])
        self.assertEqual(list((home / 'Library/LaunchAgents').iterdir()), [])

    @unittest.skipUnless(sys.platform == 'darwin', 'launchd')
    def test_a_timed_out_install_leaves_a_replacement_alone(self):
        """The owner removed the job and installed another while this installer was still waiting for its tick."""
        self.make()
        home, log = self.root.parent / 'home', self.bin / 'launchctl-calls'
        self.env.update(HOME=str(home), LAB_SERVICE_LABEL='local.chess-position-lab.test-stub', LAB_SERVICE_WAIT='2')
        plist = home / 'Library/LaunchAgents/local.chess-position-lab.test-stub.plist'
        loaded = self.bin / 'loaded'
        swap = f'{sys.executable} -c "import plistlib, sys; p = sys.argv[1]; d = plistlib.load(open(p, \'rb\')); d[\'EnvironmentVariables\'][\'LAB_SERVICE_RUN\'] = \'other\'; plistlib.dump(d, open(p, \'wb\'))" {plist}'
        (self.bin / 'launchctl').write_text(f'#!/bin/sh\necho "$1" >> {log}\ncase "$1" in print) test -f {loaded};; bootstrap) touch {loaded}; {swap};; bootout) rm -f {loaded};; esac\n')
        (self.bin / 'launchctl').chmod(0o755)
        result = self.agent('install')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('replaced', result.stderr)
        self.assertNotIn('bootout', log.read_text())
        self.assertTrue(plist.exists() and loaded.exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'launchd')
    def test_a_replacement_during_the_cleanup_keeps_its_file(self):
        """The owner installs again while this installer is removing its own job."""
        self.make()
        home, log = self.root.parent / 'home', self.bin / 'launchctl-calls'
        self.env.update(HOME=str(home), LAB_SERVICE_LABEL='local.chess-position-lab.test-stub', LAB_SERVICE_WAIT='1')
        plist = home / 'Library/LaunchAgents/local.chess-position-lab.test-stub.plist'
        loaded = self.bin / 'loaded'
        swap = f'{sys.executable} -c "import plistlib, sys; p = sys.argv[1]; d = plistlib.load(open(p, \'rb\')); d[\'EnvironmentVariables\'][\'LAB_SERVICE_RUN\'] = \'other\'; plistlib.dump(d, open(p, \'wb\'))" {plist}'
        (self.bin / 'launchctl').write_text(f'#!/bin/sh\necho "$1" >> {log}\ncase "$1" in print) test -f {loaded};; bootstrap) touch {loaded};; bootout) rm -f {loaded}; {swap};; esac\n')
        (self.bin / 'launchctl').chmod(0o755)
        result = self.agent('install')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('replaced', result.stderr)
        self.assertTrue(plist.exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'launchd')
    def test_a_run_by_the_owner_does_not_prove_the_service(self):
        self.make()
        home = self.root.parent / 'home'
        self.env.update(HOME=str(home), LAB_SERVICE_LABEL='local.chess-position-lab.test-stub', LAB_SERVICE_WAIT='3')
        loaded = self.bin / 'loaded'
        # Loading works, but only the owner's own command runs. The service never does.
        (self.bin / 'launchctl').write_text(f'#!/bin/sh\ncase "$1" in print) test -f {loaded};; bootstrap) touch {loaded}; cd {self.root}; {sys.executable} automation/control.py service >/dev/null;; '
                                            f'bootout) rm -f {loaded};; esac\n')
        (self.bin / 'launchctl').chmod(0o755)
        result = self.agent('install')
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn('did not run', result.stderr)
        self.assertFalse(loaded.exists())
        (self.bin / 'launchctl').write_text((self.bin / 'launchctl').read_text().replace(
            f'{sys.executable} automation', f'LAB_SERVICE_RUN=$(plutil -extract EnvironmentVariables.LAB_SERVICE_RUN raw "$3") {sys.executable} automation'))
        self.assertEqual(self.agent('install').returncode, 0)

    @unittest.skipUnless(sys.platform == 'darwin', 'launchd')
    def test_failed_uninstall_is_reported_and_keeps_the_file(self):
        self.make()
        home = self.root.parent / 'home'
        self.env.update(HOME=str(home), LAB_SERVICE_LABEL='local.chess-position-lab.test-stub')
        plist = home / 'Library/LaunchAgents/local.chess-position-lab.test-stub.plist'
        plist.parent.mkdir(parents=True)
        plist.write_text('x')
        (self.bin / 'launchctl').write_text('#!/bin/sh\ntest "$1" = print\n')  # bootout fails, the job stays
        (self.bin / 'launchctl').chmod(0o755)
        result = self.agent('uninstall')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('still running', result.stderr)
        self.assertTrue(plist.exists())
        (self.bin / 'launchctl').write_text('#!/bin/sh\ntest "$1" = bootout\n')
        self.assertEqual(self.agent('uninstall').returncode, 0)
        self.assertFalse(plist.exists())

    @unittest.skipUnless(sys.platform == 'darwin' and os.environ.get('LAB_TEST_LAUNCHD') == '1', 'uses the login session: LAB_TEST_LAUNCHD=1')
    def test_real_service_completes_a_task_and_uninstalls(self):
        """Owner-invoked only. No gate runs it, because killing it can leave `local.chess-position-lab.test-*` loaded."""
        self.make()
        self.env['LAB_SERVICE_LABEL'] = label = f'local.chess-position-lab.test-{os.urandom(6).hex()}'
        try:
            result = self.agent('install')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.wait(lambda: 'T1' in json.loads(self.lab('status').stdout)['completed'], 60)
        finally:
            self.agent('uninstall')
        listed = subprocess.run(['launchctl', 'list'], capture_output=True, text=True)
        self.assertEqual(listed.returncode, 0)
        self.assertNotIn(label, listed.stdout)
        self.assertFalse((Path.home() / 'Library/LaunchAgents' / (label + '.plist')).exists())
