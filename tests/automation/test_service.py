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
        self.assertEqual(set(config['EnvironmentVariables']), {'PATH'})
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
