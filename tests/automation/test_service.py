import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import unittest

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
        home = Path.home()
        self.assertTrue(launch_agent.blocked(home / 'Documents/x'))
        self.assertTrue(launch_agent.blocked(home / 'Library/Mobile Documents/x'))
        self.assertFalse(launch_agent.blocked(home / 'Developer/x'))

    @unittest.skipUnless(sys.platform == 'darwin' and os.environ.get('LAB_TEST_LAUNCHD') == '1', 'uses the login session: LAB_TEST_LAUNCHD=1')
    def test_real_service_completes_a_task_and_uninstalls(self):
        self.make()
        self.env['LAB_SERVICE_LABEL'] = 'local.chess-position-lab.test'
        try:
            result = self.agent('install')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.wait(lambda: 'T1' in json.loads(self.lab('status').stdout)['completed'], 60)
        finally:
            self.agent('uninstall')
        listed = subprocess.run(['launchctl', 'list'], capture_output=True, text=True).stdout
        self.assertNotIn('local.chess-position-lab.test', listed)
