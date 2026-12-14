"""The live checks decide gate evidence, so their own logic is tested with stand-in providers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from support import SOURCE  # noqa: F401  (adds automation/ to the path)
import live_smoke
import providers
import worker


class LiveSmokeTest(unittest.TestCase):
    def reviews(self, *answers):
        effects = [a if isinstance(a, Exception) else dict(verdict=a, findings=[] if a == 'PASS' else ['x']) for a in answers]
        with mock.patch.object(worker, 'review', side_effect=effects), mock.patch('builtins.print'):
            return live_smoke.review('claude')

    def test_review_verdicts(self):
        self.assertTrue(self.reviews(*['PASS'] * 5, 'FAIL'))
        self.assertFalse(self.reviews(*['PASS'] * 6))

    def test_a_wrong_answer_is_recorded_as_answered(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.object(live_smoke, 'implement', return_value=False), \
                mock.patch.object(live_smoke, 'review', side_effect=RuntimeError('broken fixture')), \
                mock.patch.object(sys, 'argv', ['live_smoke.py', str(Path(temp) / 'r.json')]), mock.patch('builtins.print'):
            live_smoke.main()
            rows = json.loads((Path(temp) / 'r.json').read_text())
        self.assertEqual(rows['live_codex_implements'], dict(result='fail', answered=True))
        self.assertEqual(rows['live_codex_reviews'], dict(result='fail'))  # no answer was seen

    def test_limit_does_not_hide_a_wrong_verdict(self):
        self.assertFalse(self.reviews('FAIL', providers.Quota('claude', 60)))
        with self.assertRaises(providers.Quota):
            self.reviews('PASS', providers.Quota('claude', 60))

    def implements(self, *effects):
        with mock.patch.object(worker, 'execute', side_effect=effects) as run, mock.patch('builtins.print'):
            return live_smoke.implement('claude'), [call.args[3:] for call in run.call_args_list]

    def test_repairs_continue_while_the_counterpart_is_limited(self):
        done = dict(candidate='a' * 40, reviewer='claude')
        effects = providers.Quota('codex', 60), worker.Candidate('finding'), worker.Candidate('finding'), done
        with mock.patch.object(worker, 'execute', side_effect=effects) as run, mock.patch('builtins.print'):
            with self.assertRaises(providers.Quota) as caught:  # self-reviewed, so not a cross-provider pass
                live_smoke.implement('claude')
        self.assertEqual(caught.exception.provider, 'codex')
        self.assertEqual([call.args[3:] for call in run.call_args_list], [(1, providers.PROVIDERS), (1, ('claude',)), (2, ('claude',)), (3, ('claude',))])

    def test_fixture_tests_are_regular_packages(self):
        with tempfile.TemporaryDirectory() as temp:
            repo, _, _ = live_smoke.fixture(temp, live_smoke.GOOD)
            self.assertTrue((repo / 'src/__init__.py').exists() and (repo / 'tests/__init__.py').exists())
            subprocess.run([sys.executable, *live_smoke.TASK['verify'][1:]], cwd=repo, check=True, capture_output=True)

    def test_fixture_ignores_the_owners_git_template(self):
        with tempfile.TemporaryDirectory() as temp, mock.patch.dict(os.environ, GIT_TEMPLATE_DIR=temp + '/template'):
            (Path(temp) / 'template').mkdir()
            (Path(temp) / 'template/owner-file').write_text('x')
            os.environ.update(live_smoke.OWN_GIT)
            repo, _, _ = live_smoke.fixture(temp)
            self.assertFalse((repo / '.git/owner-file').exists())

    def test_round_trip_passes_with_both_agents(self):
        self.assertTrue(self.implements(dict(candidate='a' * 40, reviewer='codex'))[0])

    def test_limited_provider_is_not_called_again(self):
        good = [dict(verdict='PASS', findings=[])] * 5 + [dict(verdict='FAIL', findings=['x'])]
        done = dict(candidate='a' * 40, reviewer='codex')
        for known, executes, expected in (
                ([], [providers.Quota('codex', 60), done], [('codex', providers.PROVIDERS), ('claude', ('claude',))]),
                (['codex'], [done], [('claude', ('claude',))])):
            with self.subTest(known=known), tempfile.TemporaryDirectory() as temp:
                report = Path(temp) / 'report'
                with mock.patch.object(worker, 'execute', side_effect=executes) as execute, mock.patch.object(worker, 'review', side_effect=good) as review, \
                        mock.patch.object(sys, 'argv', ['live', str(report), *known]), mock.patch('builtins.print'), mock.patch.dict(os.environ):
                    live_smoke.main()
                self.assertEqual([(c.args[1]['owner'], c.args[4]) for c in execute.call_args_list], expected)
                self.assertEqual({c.args[5] for c in review.call_args_list}, {'claude'})
                rows = json.loads(report.read_text())
                self.assertEqual({k: v['result'] for k, v in rows.items()}, dict(live_codex_implements='unavailable', live_codex_reviews='unavailable',
                                                                                 live_claude_implements='unavailable', live_claude_reviews='pass'))
                self.assertEqual({v['provider'] for v in rows.values() if 'provider' in v}, {'codex'})

    def test_a_limit_met_by_the_counterpart_is_reported_even_when_the_repairs_run_out(self):
        good = [dict(verdict='PASS', findings=[])] * 5 + [dict(verdict='FAIL', findings=['x'])]
        executes = [dict(candidate='a' * 40, reviewer='claude'), providers.Quota('codex', 600), *[worker.Candidate('finding')] * 3]
        with tempfile.TemporaryDirectory() as temp:
            report = Path(temp) / 'report'
            with mock.patch.object(worker, 'execute', side_effect=executes), mock.patch.object(worker, 'review', side_effect=good * 2), \
                    mock.patch.object(sys, 'argv', ['live', str(report)]), mock.patch('builtins.print'), mock.patch.dict(os.environ):
                live_smoke.main()
            rows = json.loads(report.read_text())
        self.assertEqual(rows['live_claude_implements']['result'], 'fail')
        self.assertEqual({v['provider']: v['retry_after'] for v in rows.values() if 'provider' in v}, {'codex': 600})

    def test_repairs_are_bounded(self):
        self.assertFalse(self.implements(*[worker.Candidate('finding')] * 3)[0])
        with self.assertRaises(providers.Quota):
            self.implements(providers.Quota('claude', 60))
