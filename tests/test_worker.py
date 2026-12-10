import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from automation import worker


class WorkerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        directory = Path(self.tmp.name)
        self.root, self.state = directory / 'repo', directory / 'state'
        self.root.mkdir()
        def git(*args):
            subprocess.run(['git', *args], cwd=self.root, check=True, capture_output=True)
        git('init')
        git('config', 'user.name', 'Test')
        git('config', 'user.email', 'test@example.invalid')
        git('commit', '--allow-empty', '-m', 'base')
        self.task = dict(id='M1-test', owner='codex', scope=['src'], dependencies=[],
                         acceptance='create src/answer', verify=['test', '-f', 'src/answer'])

    def run_worker(self, reviewer='PASS', path='src/answer'):
        calls = []
        def agent(name, cwd, prompt, reviewer_mode):
            calls.append((name, cwd))
            if reviewer_mode:
                return reviewer
            return __import__('json').dumps({'files': {path: '42\n'}})
        with patch.object(worker, 'invoke', side_effect=agent):
            sha = worker.execute(self.root, self.task, self.state, 1)
        return sha, calls

    def test_cross_review_and_recovery(self):
        sha, calls = self.run_worker()
        self.assertEqual(['codex', 'claude'], [name for name, _ in calls])
        self.assertNotEqual(calls[0][1], calls[1][1])
        self.assertFalse((self.root / 'src').exists())
        with patch.object(worker, 'invoke', side_effect=AssertionError):
            self.assertEqual(sha, worker.execute(self.root, self.task, self.state, 2))

    def test_rejection(self):
        with self.assertRaisesRegex(RuntimeError, 'review'):
            self.run_worker('FAIL missing coverage')

    def test_scope(self):
        with self.assertRaisesRegex(RuntimeError, 'scope'):
            self.run_worker(path='../outside')

    def test_quota(self):
        with patch.object(worker, 'invoke', side_effect=worker.Quota('limit')):
            with self.assertRaises(worker.Quota):
                worker.execute(self.root, self.task, self.state, 1)

    def test_review_quota_reuses_candidate(self):
        with patch.object(worker, 'invoke', side_effect=[
            '{"files":{"src/answer":"42"}}', worker.Quota('quota')
        ]):
            with self.assertRaises(worker.Quota):
                worker.execute(self.root, self.task, self.state, 1)
        with patch.object(worker, 'invoke', return_value='PASS') as provider:
            worker.execute(self.root, self.task, self.state, 2)
            provider.assert_called_once()
            self.assertEqual(provider.call_args.args[0], 'claude')

    def test_failed_verification_requires_repair(self):
        self.task['verify'] = ['test', '-f', 'missing']
        with self.assertRaisesRegex(RuntimeError, 'verification exited'):
            self.run_worker()
        self.assertFalse((self.state / 'workers/M1-test/verified.json').exists())

    def test_git_metadata_and_credentials_blocked(self):
        for path in ['.git/config', '.env', '.gitmodules', 'credentials.json']:
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                worker.apply_files(self.root, {path:'x'}, [path])
        worker.apply_files(self.root, {'.gitignore':'ignored\n'}, ['.gitignore'])

    def test_malformed_reply_is_bounded(self):
        with patch.object(worker, 'invoke', return_value='{}'):
            with self.assertRaisesRegex(RuntimeError, 'implementation response'):
                worker.execute(self.root, self.task, self.state, 1)
