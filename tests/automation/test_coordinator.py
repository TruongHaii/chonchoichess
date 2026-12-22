import json
import os
from pathlib import Path
import pty
import shutil
import signal
import subprocess
import sys
import time
import unittest

from contextlib import contextmanager
from unittest import mock

from support import GOOD, SOURCE, Project, alive, task
import control
import processes
import worker


class FlowTest(Project):
    def test_both_directions_integrate_once_and_stop_at_the_gate(self):
        self.make(task('T1'), task('T2', owner='claude', deps=['T1']), task('N1', 2, deps=['T2']))
        self.lab('start')
        self.lab('service')
        self.assertEqual(self.calls(), ['codex implement', 'claude review', 'claude implement', 'codex review'])
        self.assertEqual(self.git('log', '-2', '--format=%s').splitlines(), ['T2 implementation', 'T1 implementation'])
        self.assertEqual(set(self.status()['completed']), {'T1', 'T2'})
        self.assertEqual(len(self.git('worktree', 'list').splitlines()), 1)

    def test_reviewer_receives_verification_evidence(self):
        self.make(task(verify=['sh', '-c', 'echo evidence-$((40+2))']))
        self.lab('start')
        self.assertIn('evidence-42', self.prompt(1))
        self.assertIn('exit 0', self.prompt(1))

    def test_verification_failure_reaches_the_repair_prompt(self):
        self.make(task(verify=['sh', 'scripts/check']), files={'scripts/check': 'echo needle-$((40+2)); grep -q good src/answer'},
                  behave="reply = PASS if role == 'review' else edit(src__answer='good' if 'needle-42' in prompt else 'bad')")
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement', 'codex implement', 'claude review'])
        self.assertIn('T1', self.status()['completed'])

    def test_each_agent_is_told_how_it_can_read(self):
        """Codex reads through its shell. Forbidding commands outright made it review nothing."""
        self.make(task('T1'), task('T2', owner='claude', deps=['T1']))
        self.lab('start')
        for n, call in enumerate(self.calls()):
            prompt = self.prompt(n)
            self.assertIn('read-only shell commands' if call.startswith('codex') else 'Read, Glob and Grep', prompt.splitlines()[0])
            self.assertNotIn('cannot run commands', prompt)
        self.assertEqual(len(self.calls()), 4)

    def test_review_findings_reach_the_repair_prompt(self):
        self.make(behave="reply = (PASS if n > 1 else fail('src/answer:1 defect-xyz')) if role == 'review' else edit(src__answer='xyz' if 'defect-xyz' in prompt else 'bad')")
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])
        self.assertEqual(self.git('show', 'HEAD:src/answer'), 'xyz')

    def test_repair_budget_is_finite_and_owner_retry_works(self):
        self.make(task(verify=['false']))
        self.lab('start')
        for _ in range(3):
            self.lab('service')
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(self.status()['mode'], 'blocked')
        self.assertIn('exited 1', self.status()['problem'])
        self.lab('resume', ok=False)
        self.lab('resume', say='RETRY T1')
        self.assertEqual(len(self.calls()), 6)

    def test_malformed_provider_answer_is_not_a_candidate_defect(self):
        self.make(behave="reply = 'I think it passes' if role == 'review' and n < 2 else PASS if role == 'review' else edit(src__answer='1')")
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement', 'claude review', 'claude review'])
        self.assertEqual(self.job()['attempt'], 1)
        self.behave("reply = 'nonsense'")

    def test_provider_errors_are_bounded(self):
        self.make(behave="reply = edit(src__answer='1') if role == 'implement' else json.dumps(dict(verdict='FAIL', findings=[dict(line=1)]))")
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement'] + ['claude review'] * 3)
        self.assertEqual(self.status()['mode'], 'blocked')

    def test_unusable_implementations_are_bounded(self):
        self.make(behave="reply = 'nonsense'")
        self.lab('start')
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(self.status()['mode'], 'blocked')


class RecoverableFailureTest(Project):
    """Failures that once repeated forever on the same candidate."""

    def recovers(self, bad, **options):
        self.make(behave=f"reply = PASS if role == 'review' else (edit(src__answer={bad}) if n == 0 else edit(src__answer='fixed'))", **options)
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])
        self.assertEqual(self.git('show', 'HEAD:src/answer'), 'fixed')

    def test_oversized_diff(self):
        self.recovers("('y' * 80 + '\\n') * 3000")
        self.assertIn('Keep hand-written changes under', self.prompt(1))

    def test_verification_timeout(self):
        self.make(task(verify=['sh', '-c', 'grep -q fixed src/answer || sleep 60'], timeout=3),
                  behave="reply = PASS if role == 'review' else edit(src__answer='fixed' if n else 'hang')")
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])
        self.assertRegex(self.prompt(1), r'exceeded [23][.\d]* seconds')

    def test_files_left_by_verification_are_harmless(self):
        self.make(task(verify=['sh', '-c', 'touch report.xml && mkdir -p node_modules && touch node_modules/x']))
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement', 'claude review'])
        self.assertIn('T1', self.status()['completed'])

    def test_failed_dependency_step(self):
        self.make(task(environments=['npm']), behave="reply = PASS if role == 'review' else edit(src__answer='1')")
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement'] * 3)
        self.assertIn('package-lock.json is missing', self.prompt(1))

    def test_rejected_edit_is_explained(self):
        self.make(behave="reply = PASS if role == 'review' else (edit(lib__x='1') if n == 0 else edit(src__answer='1'))")
        self.lab('start')
        self.assertIn('lib/x: outside the permitted scope', self.prompt(1))
        self.assertIn('T1', self.status()['completed'])

    def test_owed_review_goes_with_a_dropped_candidate(self):
        for action in ('discard', 'moved branch'):
            with self.subTest(action=action):
                self.make()
                self.lab('pause')
                head = self.git('rev-parse', 'HEAD')
                old = self.git('rev-parse', 'HEAD~1')
                dropped = self.git('commit-tree', '-p', old, '-m', 'never integrated', 'HEAD^{tree}')
                self.sql(f"INSERT INTO jobs(id,base,attempt,phase,candidate) VALUES('T1','{old}',1,'verified','{dropped}')")
                self.sql(f"INSERT INTO owed(task,base,revision,reviewer) VALUES('T1','{old}','{head}','nobody')")
                if action == 'discard':
                    self.lab('discard', 'T1', say='DISCARD T1')
                else:
                    self.lab('resume')
                self.assertEqual(self.status()['cross_reviews_owed'], {})

    def test_lock_resolution_timeout_is_explained_to_the_agent(self):
        self.make()
        code = ("import subprocess, sys; sys.path.insert(0, 'automation'); import control, sandbox, worker\n"
                "def slow(*a, **k): raise subprocess.TimeoutExpired('pip-compile', 900)\n"
                "sandbox.generate_lock = slow\n"
                "task = dict(control.tasks()[0], generate_locks=['python'])\n"
                "try: worker.execute(control.ROOT, task, control.ROOT / '.git/chess-lab', 1)\n"
                "except worker.Candidate as error: print(error)")
        output = subprocess.run([sys.executable, '-c', code], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertIn('exceeded 900 seconds', output.stdout, output.stderr)
        self.assertIn('exceeded 900 seconds', self.checkpoint()['refused'])

    def test_discard_removes_the_candidate(self):
        self.make(task(verify=['false']))
        self.lab('start')
        self.lab('discard', 'T1', say='DISCARD T1')
        self.assertEqual(self.status()['jobs'], [])
        self.assertFalse((self.root / '.git/chess-lab/workers/T1/checkpoint.json').exists())


class AvailabilityTest(Project):
    LIMITED = "code = int(me == %r); reply = \"You've hit your session limit · resets in 2 hours\" if code else (PASS if role == 'review' else edit(src__answer=str(n)))"

    def test_claude_covers_codex_and_cross_review_is_owed(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement', 'claude implement', 'claude review'])
        status = self.status()
        self.assertEqual(status['cross_reviews_owed'], {'T1': 'codex'})
        self.assertFalse(status['providers']['codex']['available'])
        self.assertAlmostEqual(status['providers']['codex']['until'] - time.time(), 7260, delta=60)

    def test_codex_covers_claude(self):
        self.make(behave=self.LIMITED % 'claude')
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement', 'claude review', 'codex review'])
        self.assertEqual(self.status()['cross_reviews_owed'], {'T1': 'claude'})

    def test_returning_provider_settles_the_owed_review_before_new_work(self):
        self.make(task('T1'), task('T2', deps=['T1'], verify=['true']), behave=self.LIMITED % 'codex')
        self.lab('start')
        self.assertEqual(set(self.status()['cross_reviews_owed']), {'T1', 'T2'})
        self.behave(GOOD)
        self.sql("UPDATE providers SET until=0")
        before = len(self.calls())
        self.lab('service')
        self.assertEqual(self.calls()[before:], ['codex review', 'codex review'])
        self.assertEqual(self.status()['cross_reviews_owed'], {})

    def test_late_reviewer_sees_the_verification_evidence(self):
        self.make(task(verify=['sh', '-c', 'echo checked-here']), behave=self.LIMITED % 'codex')
        self.lab('start')
        self.behave(GOOD)
        self.sql('UPDATE providers SET until=0')
        before = len(self.calls())
        self.lab('service')
        self.assertIn('exit 0, output tail:\nchecked-here', self.prompt(before))

    def test_owed_review_survives_the_approval_and_can_reopen_an_earlier_task(self):
        self.make(task('T1'), task('N1', 2, deps=['T1'], verify=['true'], acceptance='next'), behave=self.LIMITED % 'codex')
        self.lab('start')
        self.evidence(1, reviews=('claude',))
        self.lab('approve', '1', say='APPROVE M1 WITHOUT CODEX REVIEW')
        self.assertEqual(self.status()['cross_reviews_owed'], {'T1': 'codex'})
        self.behave("reply = (fail('late-defect') if 'already integrated' in prompt else PASS) if role == 'review' else edit(src__answer=str(n))")
        self.sql('UPDATE providers SET until=0')
        self.lab('service')
        self.assertEqual(set(self.status()['completed']), {'T1', 'N1'})
        self.assertEqual(self.status()['cross_reviews_owed'], {})
        subjects = self.git('log', '--format=%s').splitlines()
        self.assertEqual([x for x in subjects if 'implementation' in x], ['N1 implementation', 'T1 implementation', 'T1 implementation'])

    def test_late_rejection_after_the_last_approval_opens_that_gate_again(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        head = self.git('rev-parse', 'HEAD')
        for n in range(1, 6):
            self.sql(f"INSERT OR REPLACE INTO approvals(milestone,revision) VALUES({n},'{head}')")
        self.sql('UPDATE scheduler SET milestone=6')
        self.behave("reply = (fail('late-defect') if 'already integrated' in prompt else PASS) if role == 'review' else edit(src__answer='repaired')")
        self.sql('UPDATE providers SET until=0')
        self.lab('service')
        self.assertEqual(self.git('show', 'HEAD:src/answer'), 'repaired')
        self.assertEqual(self.status()['milestone'], 5)  # the public site is the last milestone
        self.assertNotIn('5', self.status()['approvals'])
        self.evidence(5)
        self.lab('approve', '5', say='APPROVE M5')

    def test_late_rejection_reopens_the_task(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        self.behave("reply = (PASS if n > 4 else fail('late-defect')) if role == 'review' else edit(src__answer='repaired')")
        self.sql("UPDATE providers SET until=0")
        self.lab('service')
        self.assertIn('late-defect', self.prompt(4))
        self.assertEqual(self.git('show', 'HEAD:src/answer'), 'repaired')

    def reopened(self, behave):
        """T1 is integrated by Claude alone, then rejected by Codex. Returns the number of earlier calls."""
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        self.behave("late = 'already integrated' in prompt\nreply = fail('late-defect') if late else PASS if role == 'review' else edit(src__answer='repaired')\n" + behave)
        self.sql('UPDATE providers SET until=0')
        return len(self.calls())

    def test_reopened_earlier_task_closes_the_gate_and_is_finished_after_the_last_one(self):
        self.make(task('T1'), task('N1', 4, deps=['T1'], verify=['true']))
        self.lab('start')
        self.evidence(1)
        self.lab('approve', '1', say='APPROVE M1')
        self.sql("INSERT INTO approvals(milestone,revision) SELECT 3,revision FROM approvals WHERE milestone=1")
        self.sql('UPDATE scheduler SET milestone=4')
        self.lab('start')
        self.sql("UPDATE jobs SET phase='working' WHERE id='T1'")
        self.evidence(4)
        self.assertIn('Open tasks: T1', self.lab('approve', '4', say='APPROVE M4', ok=False).stderr)
        self.sql("UPDATE jobs SET phase='done' WHERE id='T1'")
        self.lab('approve', '4', say='APPROVE M4')
        job = self.git('rev-parse', 'HEAD')
        self.sql(f"INSERT INTO owed(task,base,revision,reviewer) VALUES('T1','{job}','{job}','codex')")
        self.lab('service')
        self.assertEqual(self.status()['cross_reviews_owed'], {})

    def test_logged_out_agent_is_covered_like_a_limited_one(self):
        self.make()
        fake = (self.bin / 'codex').read_text()
        (self.bin / 'codex').write_text(fake.replace('Logged in using ChatGPT', 'Not logged in'))
        self.lab('start')
        status = self.status()
        self.assertIn('T1', status['completed'])
        self.assertEqual(self.calls(), ['claude implement', 'claude review'])
        self.assertEqual(status['cross_reviews_owed'], {'T1': 'codex'})
        self.assertIn('codex is not installed or needs its subscription login', self.lab('logs').stdout)
        (self.bin / 'codex').write_text(fake)
        self.sql('UPDATE providers SET until=0')
        self.lab('service')
        self.assertEqual(self.status()['cross_reviews_owed'], {})

    def test_late_rejections_are_bounded(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        for round_ in range(1, 4):
            self.assertEqual(self.status()['mode'], 'ready', round_)
            # Codex rejects the integrated commit, then is limited again, so Claude repairs and accepts alone.
            self.behave("late = 'already integrated' in prompt; code = int(me == 'codex' and not late)\n"
                        "reply = 'usage limit reached' if code else fail('late-defect') if late else PASS if role == 'review' else edit(src__answer=str(n))")
            self.sql('UPDATE providers SET until=0')
            self.lab('service')
        self.assertEqual(self.status()['mode'], 'blocked')
        self.assertIn('reopened 3 times', self.status()['problem'])
        self.lab('resume', say='RETRY T1')
        self.assertEqual(self.job()['reopened'], 0)

    def test_crash_after_a_late_rejection_keeps_it(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        # The coordinator died after the findings reached the disk and before the queue was updated.
        folder = self.root / '.git/chess-lab/workers/T1'
        (folder / 'checkpoint.json').write_text(json.dumps(dict(late='- late-defect', rejected=self.job()['candidate'])))
        self.behave("reply = edit(src__answer=str(n)) if role == 'implement' else PASS")
        self.sql('UPDATE providers SET until=0')
        before = len(self.calls())
        self.lab('service')
        self.assertEqual(self.calls()[before:], ['codex implement', 'claude review'])
        self.assertIn('late-defect', self.prompt(before))
        self.assertEqual(self.status()['cross_reviews_owed'], {})

    def test_failing_integration_is_bounded(self):
        self.make()
        self.lab('start')
        candidate = self.job()['candidate']
        self.sql("UPDATE jobs SET phase='verified'")
        self.git('reset', '-q', '--hard', 'HEAD~1')
        lock = self.root / '.git/index.lock'
        lock.touch()
        for count in range(1, 4):
            self.assertNotEqual(self.status()['mode'], 'blocked', count)
            self.lab('service', ok=False)
        self.assertEqual(self.status()['mode'], 'blocked')
        lock.unlink()
        self.lab('resume', say='RETRY T1')
        self.assertEqual(self.git('rev-parse', 'HEAD'), candidate)
        self.assertIn('T1', self.status()['completed'])

    def test_owed_review_waits_until_the_task_is_integrated(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        self.sql("UPDATE jobs SET phase='verified'")  # stopped between the verdict and the merge
        self.git('reset', '-q', '--hard', 'HEAD~1')
        self.behave("reply = PASS if 'already integrated' in prompt else fail('unexpected')")
        self.sql('UPDATE providers SET until=0')
        before = len(self.calls())
        self.lab('service')
        self.assertIn('T1 verified and integrated', self.lab('logs').stdout.splitlines()[-2])
        self.assertIn('T1 cross-reviewed by codex', self.lab('logs').stdout.splitlines()[-1])
        self.assertEqual(self.calls()[before:], ['codex review'])

    def test_findings_survive_refused_edits_and_reach_the_reviewer(self):
        before = self.reopened("if role == 'implement' and n == 4: reply = edit(lib__x='1')")
        self.lab('service')
        self.assertEqual(self.calls()[before:], ['codex review', 'codex implement', 'codex implement', 'claude review'])
        for n in range(before + 1, before + 4):
            self.assertIn('late-defect', self.prompt(n))
        self.assertIn('outside the permitted scope', self.prompt(before + 2))
        self.assertIn('T1', self.status()['completed'])

    def test_findings_survive_a_discarded_candidate(self):
        before = self.reopened("if role == 'implement': reply = edit(lib__x='1')")
        self.lab('service')
        self.assertEqual(self.status()['mode'], 'blocked')
        self.lab('discard', 'T1', say='DISCARD T1')
        self.behave(GOOD)
        self.sql("UPDATE scheduler SET mode='ready'")
        count = len(self.calls())
        self.assertGreater(count, before)
        self.lab('service')
        self.assertIn('late-defect', self.prompt(count))
        self.assertIn('late-defect', self.prompt(count + 1))

    def test_findings_survive_a_failed_verification(self):
        self.make(task(verify=['sh', '-c', '! grep -q broken src/answer || { echo test-output; exit 1; }']),
                  behave="reply = (fail('defect-A') if n == 1 else PASS) if role == 'review' else edit(src__answer='broken' if n == 2 else str(n))")
        self.lab('start')
        self.assertEqual(self.calls(), ['codex implement', 'claude review', 'codex implement', 'codex implement', 'claude review'])
        for n in (2, 3, 4):
            self.assertIn('defect-A', self.prompt(n))
        self.assertIn('test-output', self.prompt(3))
        self.assertIn('T1', self.status()['completed'])

    def test_findings_survive_a_moved_branch(self):
        before = self.reopened("if role == 'review' and not late: code = 1; reply = 'usage limit reached'")
        self.lab('service')
        self.assertIn('T1', [job['id'] for job in self.status()['jobs'] if job['phase'] == 'working'])
        self.commit('owner note')
        self.behave(GOOD)
        self.sql("UPDATE scheduler SET mode='ready'")
        self.sql('UPDATE providers SET until=0')
        count = len(self.calls())
        self.lab('service')
        self.assertEqual(self.calls()[count:], ['codex implement', 'claude review'])
        self.assertIn('late-defect', self.prompt(count))
        self.assertIn('late-defect', self.prompt(count + 1))

    def test_both_limited_sleeps_then_service_resumes_without_spending_attempts(self):
        self.make(behave="code = 1; reply = \"You've hit your usage limit.\"")
        self.lab('start')
        self.assertEqual(self.status()['mode'], 'quota')
        self.lab('service')
        self.assertEqual(len(self.calls()), 2)
        self.behave(GOOD)
        self.sql('UPDATE scheduler SET wake=1')
        self.sql('UPDATE providers SET until=1')
        self.lab('service')
        self.assertEqual(self.job()['attempt'], 1)
        self.assertIn('T1', self.status()['completed'])

    def test_review_that_mentions_rate_limits_is_a_finding(self):
        self.make(behave="reply = fail('importer ignores HTTP 429, rate limit reached') if role == 'review' else edit(src__answer=str(n))")
        self.lab('start')
        self.assertEqual(self.status()['mode'], 'blocked')
        self.assertTrue(self.status()['providers']['claude']['available'])
        self.assertIn('ignores HTTP 429', self.prompt(2))

    def test_other_codex_failures_are_not_limits(self):
        self.make(task(acceptance='handle HTTP 429 and rate limit reached'), behave="code = int(me == 'codex'); reply = 'network unreachable' if code else PASS")
        self.lab('start')
        self.assertTrue(self.status()['providers']['codex']['available'])
        self.assertIn('network unreachable', self.status()['problem'])

    def test_failing_owed_review_is_bounded(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        self.behave("reply = 'nonsense'")
        self.sql('UPDATE providers SET until=0')
        before = len(self.calls())
        for _ in range(3):
            self.lab('service')
        self.assertEqual(len(self.calls()) - before, 3)
        self.assertEqual(self.status()['mode'], 'blocked')
        self.assertIn('Late cross-review', self.status()['problem'])

    def test_owed_reviews_have_their_own_error_budgets(self):
        self.make(behave=self.LIMITED % 'codex')
        self.lab('start')
        head = self.git('rev-parse', 'HEAD')
        self.sql(f"INSERT OR REPLACE INTO jobs(id,base,attempt,phase,candidate) VALUES('T2','{head}',1,'done','{head}')")
        self.sql(f"INSERT OR REPLACE INTO owed(task,base,revision,reviewer) VALUES('T2','{head}','{head}','claude')")
        self.behave("reply = 'nonsense'")
        self.sql('UPDATE providers SET until=0')
        self.lab('service')
        self.assertEqual(dict(self.sql('SELECT task,errors FROM owed')), {'T1': 3, 'T2': 0})

    def test_limit_during_review_keeps_the_candidate(self):
        self.make(behave="code = int(role == 'review'); reply = 'usage limit reached' if code else edit(src__answer='1')")
        self.lab('start')
        self.behave(GOOD)
        self.sql('UPDATE scheduler SET wake=1')
        self.sql('UPDATE providers SET until=1')
        self.lab('service')
        self.assertEqual([c for c in self.calls() if 'implement' in c], ['codex implement'])


class CrashTest(Project):
    def test_killed_coordinator_leaves_no_agent_and_resumes(self):
        for sig in (signal.SIGKILL, signal.SIGTERM):
            for role in ('implement', 'review'):
                with self.subTest(signal=sig.name, role=role):
                    self.make(behave=f"if role == {role!r}: time.sleep(60)\n" + GOOD)
                    process = self.popen('start')
                    self.wait(lambda: any(role in c for c in self.calls()) and (self.bin / 'pid').exists())
                    time.sleep(.3)
                    agent = int((self.bin / 'pid').read_text())
                    process.send_signal(sig)
                    process.wait()
                    if sig == signal.SIGTERM:
                        self.wait(lambda: not alive(agent), 5)
                    self.behave(GOOD)
                    self.lab('resume')
                    self.assertFalse(alive(agent))
                    self.assertIn('T1', self.status()['completed'])
                    self.assertEqual(len(self.git('worktree', 'list').splitlines()), 1)
                    self.assertEqual([p for p in (self.root / '.git/chess-lab/workers/T1').iterdir() if p.is_dir()], [])
                    self.assertEqual(len([c for c in self.calls() if 'implement' in c]), 2 if role == 'implement' else 1)

    def test_crash_loop_is_finite(self):
        self.make(behave='os.kill(os.getppid(), signal.SIGKILL); reply = ""')
        for _ in range(6):
            self.lab('service', ok=None)
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(self.status()['mode'], 'blocked')
        self.assertIn('Interrupted', self.status()['problem'])

    def test_crash_between_merge_and_journal_is_idempotent(self):
        self.make()
        self.lab('start')
        head = self.git('rev-parse', 'HEAD')
        self.sql("UPDATE jobs SET phase='verified'")
        self.lab('resume')
        self.assertEqual(head, self.git('rev-parse', 'HEAD'))
        self.assertEqual(self.job()['phase'], 'done')

    def test_commit_after_a_crash_between_merge_and_journal_keeps_the_candidate_and_its_review(self):
        self.make(behave=AvailabilityTest.LIMITED % 'codex')
        self.lab('start')
        self.assertEqual(self.status()['cross_reviews_owed'], {'T1': 'codex'})
        self.sql("UPDATE jobs SET phase='verified'")  # the crash came after the merge and before this record
        (self.root / 'owner.txt').write_text('work of the owner')
        self.commit('owner')
        before = len(self.calls())
        self.lab('start')
        self.assertEqual(self.job()['phase'], 'done')
        self.assertEqual(len(self.calls()), before)
        self.assertEqual(self.status()['cross_reviews_owed'], {'T1': 'codex'})

    def test_moved_branch_restarts_the_task(self):
        self.make(behave='os.kill(os.getppid(), signal.SIGKILL); reply = ""')
        self.lab('start', ok=None)
        self.behave(GOOD)
        self.commit('owner note')
        self.lab('service')
        self.assertIn('T1', self.status()['completed'])
        self.assertIn('restarted on', self.lab('logs').stdout)

    def test_stall_reason_is_visible(self):
        self.make()
        (self.root / 'junk').write_text('x')
        for _ in range(3):
            self.lab('service', ok=False)
        self.assertIn('uncommitted changes', self.status()['problem'])
        self.assertEqual(self.lab('logs').stdout.count('uncommitted changes'), 1)
        (self.root / 'junk').unlink()
        self.lab('service')
        self.assertEqual(self.status()['problem'], '')


class OperatorTest(Project):
    def test_start_after_stop_runs(self):
        self.make()
        self.lab('stop')
        self.lab('service')
        self.assertEqual(self.calls(), [])
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])

    def test_pause_and_stop_wait_for_the_stage_and_not_for_the_task(self):
        for action, stage, done in (('pause', 'implement', ['codex implement']), ('stop', 'verify', ['codex implement'])):
            with self.subTest(stage=stage):
                self.make(task(verify=['sh', 'scripts/check']), files={'scripts/check': 'sleep 3' if stage == 'verify' else 'true'},
                          behave=GOOD if stage == 'verify' else 'time.sleep(3)\n' + GOOD)
                process = self.popen('start')
                point = self.root / '.git/chess-lab/workers/T1/checkpoint.json'
                self.wait(lambda: self.calls() if stage == 'implement' else point.exists() and json.loads(point.read_text())['phase'] == 'verify')
                self.lab(action)
                process.wait(60)
                self.assertEqual(self.calls(), done)
                self.assertEqual(json.loads(point.read_text())['phase'], 'verify' if stage == 'implement' else 'review')
                self.behave(GOOD)
                self.lab('resume')
                self.lab('start')
                self.assertEqual(self.calls(), ['codex implement', 'claude review'])
                self.assertIn('T1', self.status()['completed'])

    def test_killed_verification_leaves_no_folder_and_no_process(self):
        self.make(task(verify=['sh', 'scripts/check']), files={'scripts/check': 'pwd > "$TMPDIR/../place"; sleep 60'})
        process = self.popen('start')
        records = self.root / '.git/chess-lab/boxes'
        boxes = lambda: [Path(record.read_text()) for record in records.glob('*')]
        self.wait(lambda: any((box / 'place').exists() for box in boxes()))
        box = boxes()[0]
        self.addCleanup(shutil.rmtree, box, True)
        process.kill()
        process.wait()
        lost = subprocess.Popen(['sleep', '60'], cwd=box / 'work', start_new_session=True)  # a child that the watcher missed
        self.addCleanup(lost.kill)
        self.assertTrue(box.exists())
        self.lab('pause')
        self.lab('setup')
        self.assertIsNotNone(lost.wait(5))
        self.assertFalse(box.exists() or boxes())

    def test_second_coordinator_is_refused_clearly(self):
        self.make(behave='time.sleep(60)\n' + GOOD)
        process = self.popen('start')
        self.wait(lambda: self.calls())
        self.assertIn('already running', self.lab('start', ok=False).stderr)
        self.lab('service')
        self.assertEqual(len(self.calls()), 1)
        process.terminate()
        process.wait()

    def test_setup_is_explicit_and_branch_can_change(self):
        self.make(approve=False)
        self.git('branch', 'm1/integration')
        (self.root / 'automation/preflight.py').write_text('')  # the fake CLIs have no help text
        subprocess.run(['./lab', 'setup', '--branch', 'm1/integration'], cwd=self.root, env=self.env, check=True, capture_output=True)
        self.assertEqual(self.status()['branch'], 'm1/integration')
        self.lab('setup', '--branch', 'missing', ok=False)
        self.lab('setup')  # on another branch, without naming one
        self.assertEqual(self.status()['branch'], 'm1/integration')

    def test_failed_first_setup_leaves_nothing_behind(self):
        self.make(approve=False)
        queue = self.root / '.git/chess-lab/queue.sqlite'
        queue.unlink()
        self.lab('setup', '--branch', 'missing', ok=False)
        self.assertFalse(queue.exists())
        queue.touch()  # what an older version could leave
        self.assertIn('Run ./lab setup', self.lab('status', ok=False).stderr)
        self.lab('setup')
        self.assertEqual(self.status()['milestone'], 0)

    def test_service_behind_a_running_coordinator_still_reports(self):
        self.make(behave="time.sleep(60)")
        process = self.popen('start')
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        self.wait(lambda: self.calls())
        before = self.status()['ticked']
        self.lab('service')
        self.assertGreater(self.status()['ticked'], before)

    def test_credentials_in_failures_stay_out_of_the_journal(self):
        token = 'ghp_' + 'a1B2c3D4e5' * 4
        self.make(task(verify=['sh', '-c', 'printf "ghp_"; printf "a1B2c3D4e5%.0s" 1 2 3 4; exit 1']))
        self.lab('start', ok=None)
        self.assertEqual(self.status()['mode'], 'blocked')
        shown = self.lab('logs').stdout + self.lab('status').stdout
        self.assertIn('[redacted]', shown)
        self.assertNotIn(token[:20], shown)

    def test_credential_across_the_cut_is_not_shown_in_part(self):
        filler = 6000 - 20  # the last 6000 characters start inside the token
        self.make(task(verify=['sh', '-c', f'printf "ghp_"; printf "a1B2c3D4e5%.0s" 1 2 3 4; printf " "; head -c {filler} /dev/zero | tr "\\0" "."; exit 1']))
        self.lab('start', ok=None)
        everything = self.lab('logs').stdout + self.lab('status').stdout + json.dumps(self.checkpoint()) + self.prompt(1)
        self.assertIn('exited 1', everything)
        self.assertNotIn('D4e5a1B2', everything)  # spans two repeats, so the printed command cannot match

    def test_completions_recorded_by_the_integrator_are_not_repeated(self):
        self.make(task('T1'), task('T2', deps=['T1'], verify=['true']))
        (self.root / 'docs/agent/completed.json').write_text(json.dumps({'T1': {'commit': self.git('rev-parse', 'HEAD')}}))
        self.commit('record T1')
        self.lab('start')
        self.assertEqual(len([c for c in self.calls() if 'implement' in c]), 1)
        self.assertIn('ONLY T2', self.prompt(0))

    def test_older_completion_record_does_not_hide_a_reopened_task(self):
        self.make()
        self.lab('start')
        record = self.root / 'docs/agent/completed.json'
        record.write_text(json.dumps({'T1': {'commit': self.git('rev-parse', 'HEAD')}}))
        self.commit('record T1')
        head = self.git('rev-parse', 'HEAD')
        self.sql(f"INSERT INTO owed(task,base,revision,reviewer) VALUES('T1','{self.git('rev-parse', 'HEAD~2')}','{self.git('rev-parse', 'HEAD~1')}','claude')")
        self.behave("code = int('already integrated' not in prompt); reply = 'usage limit reached' if code else fail('late-defect')")
        self.lab('start')
        self.assertNotIn('T1', self.status()['completed'])
        self.lab('discard', 'T1', say='DISCARD T1')
        self.assertNotIn('T1', self.status()['completed'])
        record.write_text(json.dumps({'T1': {'commit': head}}))  # still from before the rejection
        self.commit('record T1 again')
        self.assertNotIn('T1', self.status()['completed'])
        (self.root / 'fix.txt').write_text('repaired by hand')
        self.commit('repair')
        record.write_text(json.dumps({'T1': {'commit': self.git('rev-parse', 'HEAD')}}))
        self.commit('record the repair')
        self.assertIn('T1', self.status()['completed'])


class GateTest(Project):
    def test_gate_needs_terminal_exact_phrase_and_current_milestone(self):
        self.make(approve=False)
        self.evidence(0)
        self.lab('approve', '0', ok=False)
        self.lab('approve', '0', say='yes', ok=False)
        self.lab('approve', '1', say='APPROVE M1', ok=False)
        for action in ('start', 'resume', 'service'):
            self.lab(action)
        self.assertEqual(self.calls(), [])
        self.lab('reject', '0', say='REJECT M0')
        self.assertEqual(self.status()['milestone'], 0)
        self.lab('approve', '0', say='APPROVE M0')
        self.assertEqual(self.status()['milestone'], 1)

    def test_evidence_must_match_the_code(self):
        self.make(approve=False)
        self.evidence(0)
        path = self.root / 'automation/worker.py'
        path.write_text(path.read_text() + '\n# changed after testing\n')
        self.commit('change the worker')
        self.assertIn('different code', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_changed_requirements_need_new_evidence(self):
        for name in ('CHESS_POSITION_LAB_MASTER_SPEC.md', 'docs/adr/0001-x.md', 'docs/agent/M0-REQUIREMENTS.md', 'unittest.py'):
            with self.subTest(name=name):
                self.make(approve=False)
                self.evidence(0)
                (self.root / name).parent.mkdir(parents=True, exist_ok=True)
                (self.root / name).write_text('changed')
                self.commit('change a requirement')
                self.assertIn('different code', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_work_stays_on_top_of_the_approved_revision(self):
        self.make()
        self.git('reset', '-q', '--hard', 'HEAD~1')  # drops the approved commit
        self.assertIn('approved M0', self.lab('start', ok=False).stderr)
        self.assertEqual(self.calls(), [])

    def test_results_are_not_stored_for_a_branch_that_moved(self):
        self.make(approve=False, behave="subprocess.run(['git', 'commit', '-q', '--allow-empty', '-m', 'moved'], cwd=%r); reply = PASS")
        self.evidence(0, reviews=())
        self.behave((self.bin / 'behave.py').read_text() % str(self.root))
        self.assertIn('branch moved', self.lab('review', '0', '--by', 'claude', ok=False).stderr)
        self.assertEqual(json.loads((self.root / 'docs/agent/evidence/m0.json').read_text())['reviews'], {})

    def test_verdict_on_old_code_keeps_the_rejection_of_new_code(self):
        """HEAD moves during the review. The PASS belongs to the code the reviewer read."""
        self.make(approve=False, behave="reply = fail('defect')")
        old = self.git('rev-parse', 'HEAD')
        (self.root / 'README.md').write_text('new code')
        self.commit('new code')
        self.evidence(0)
        new = self.git('rev-parse', 'HEAD')
        self.lab('review', '0', '--by', 'codex')
        self.git('checkout', '--', '.')
        self.git('reset', '-q', '--hard', old)
        self.evidence(0)
        self.behave(f"subprocess.run(['git', 'reset', '-q', '--hard', {new!r}], cwd={str(self.root)!r}); reply = PASS")
        self.assertIn('branch moved', self.lab('review', '0', '--by', 'codex', ok=False).stderr)
        self.assertIn('review of this code by codex did not pass', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_crashed_live_run_does_not_keep_old_passes(self):
        self.make(approve=False)
        self.evidence(0)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        self.commit('stub')
        self.evidence(0)
        path = self.root / 'automation/live_smoke.py'
        path.write_text('raise SystemExit(1)')
        self.commit('crash')
        self.lab('verify', '0', ok=False)
        checks = json.loads((self.root / 'docs/agent/evidence/m0.json').read_text())['checks']
        self.assertEqual({k: v['result'] for k, v in checks.items() if k.startswith('live')}, dict.fromkeys([k for k in checks if k.startswith('live')], 'fail'))
        self.assertEqual(len(checks), 5)

    def test_evidence_rows_are_checked_one_by_one(self):
        for row, reason in ((dict(exit=1), 'exit status 1'), (dict(result='unavailable', provider='codex'), 'check tests is unavailable'),
                            (dict(revision='OLD'), 'different code'), (dict(revision='0' * 40), 'different code')):
            with self.subTest(row=row):
                self.make(approve=False)
                old = self.git('rev-parse', 'HEAD')
                (self.root / 'README.md').write_text('newer')
                self.commit('newer')
                self.evidence(0, checks={'tests': {**row, **({'revision': old} if row.get('revision') == 'OLD' else {})}})
                self.assertIn(reason, self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_restored_evidence_does_not_undo_a_failed_rerun(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        (self.root / 'automation/live_smoke.py').write_text('raise SystemExit(1)')
        self.commit('stub')
        self.evidence(0)
        self.lab('verify', '0', ok=False)
        self.git('checkout', '--', '.')
        self.assertIn('did not pass', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)
        # A later failure of other code does not make this one forgotten.
        tested = self.git('rev-parse', 'HEAD')
        (self.root / 'README.md').write_text('other code')
        self.commit('other code')
        self.lab('verify', '0', ok=False)
        self.git('checkout', '--', '.')
        self.git('reset', '-q', '--hard', tested)
        self.assertIn('did not pass', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_one_check_cannot_change_the_next(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\necho "raise SystemExit(1)" > automation/live_smoke.py\n')
        names = [n for n in ('live_codex_implements', 'live_claude_implements', 'live_codex_reviews', 'live_claude_reviews')]
        (self.root / 'automation/live_smoke.py').write_text(f"import json, sys\nopen(sys.argv[1], 'w').write(json.dumps(dict.fromkeys({names!r}, dict(result='pass'))))\n")
        self.commit('stub')
        self.lab('verify', '0')

    def test_checks_run_on_the_commit_and_keep_diagnostics_private(self):
        self.make(approve=False)
        names = ' '.join(n for n in ('live_codex_implements', 'live_claude_implements', 'live_codex_reviews', 'live_claude_reviews'))
        token = 'ghp_' + 'a1B2c3D4e5' * 4
        # The first check edits the integration checkout. The second must still be the committed version.
        (self.root / 'lab').write_text(f'#!/bin/sh\necho "raise SystemExit(1)" > {self.root}/automation/live_smoke.py\n')
        (self.root / 'automation/live_smoke.py').write_text(f"import json, sys\nprint('private prompt {token}')\nopen(sys.argv[1], 'w').write(json.dumps(dict.fromkeys('{names}'.split(), dict(result='pass'))))\n")
        self.commit('stub')
        output = self.lab('verify', '0').stdout
        self.assertNotIn(token, output)
        self.assertNotIn('private prompt', (self.root / 'docs/agent/evidence/m0.json').read_text())
        self.assertEqual(len(self.git('worktree', 'list').splitlines()), 1)

    def test_printed_text_cannot_imitate_a_result(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        (self.root / 'automation/live_smoke.py').write_text(
            "import json, sys\nopen(sys.argv[1], 'w').write(json.dumps(dict(live_codex_implements=dict(result='fail'))))\nprint('RESULT live_codex_implements pass')\n")
        self.commit('stub')
        self.lab('verify', '0', ok=False)
        checks = json.loads((self.root / 'docs/agent/evidence/m0.json').read_text())['checks']
        self.assertEqual(checks['live_codex_implements']['result'], 'fail')

    def test_release_review_needs_the_checks_and_counts_only_for_them(self):
        self.make(approve=False, behave='reply = PASS')
        self.assertIn('./lab verify 0', self.lab('review', '0', '--by', 'codex', ok=False).stderr)
        self.assertEqual(self.calls(), [])
        self.evidence(0, reviews=(), checks=dict(tests=dict(exit=1)))
        self.assertIn('exit status 1', self.lab('review', '0', '--by', 'codex', ok=False).stderr)
        self.assertEqual(self.calls(), [])
        self.evidence(0, reviews=(), checks=dict(tests=dict(exit=0)))
        self.lab('review', '0', '--by', 'codex')
        self.assertIn('"live_claude_reviews"', self.prompt(0))
        self.commit('review')
        path = self.root / 'docs/agent/evidence/m0.json'
        data = json.loads(path.read_text())
        data['checks']['tests']['seconds'] = 1  # a later run
        path.write_text(json.dumps(data))
        self.commit('verified again')
        self.assertIn('no independent review', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)
        # A fresh review by one agent leaves the other one missing, which the owner can accept by name.
        self.lab('review', '0', '--by', 'claude')
        self.commit('reviewed again')
        self.lab('approve', '0', say='APPROVE M0', ok=False)
        self.lab('approve', '0', say='APPROVE M0 WITHOUT CODEX REVIEW')

    def test_a_release_review_that_answers_clears_the_strikes_of_its_provider(self):
        self.make(approve=False, behave='reply = PASS')
        self.evidence(0, reviews=())
        self.sql('UPDATE providers SET strikes=2 WHERE name="codex"')
        self.lab('review', '0', '--by', 'codex')
        self.assertEqual(self.sql('SELECT strikes FROM providers WHERE name="codex"'), [(0,)])

    def test_verdict_reaches_the_reviewed_commit_when_the_branch_moves_first(self):
        self.make(approve=False)
        self.evidence(0, reviews=())
        reviewed = self.git('rev-parse', 'HEAD')
        (self.root / 'new.txt').write_text('other code')
        self.commit('other code')
        other = self.git('rev-parse', 'HEAD')
        self.git('reset', '-q', '--hard', reviewed)
        code = ("import sys; sys.path.insert(0, 'automation'); import control, evidence, worker\n"
                "state = control.state_dir(); db = control.database(state)\n"
                "answer = dict(verdict='FAIL', findings=['x']); worker.review = lambda *a, **k: answer\n"
                "old = control.git('rev-parse', 'HEAD'); real = evidence.load\n"
                "def load(*a, **k):\n"
                "    found = real(*a, **k)\n"
                f"    control.git('reset', '-q', '--hard', '{other}')\n"
                "    return found\n"
                "evidence.load = load\n"
                "try: control.release_review(db, state, 0, 'codex')\n"
                "except ValueError as error: print(error)\n"
                "print(control.rejected(0, 'codex', old).exists(), control.rejected(0, 'codex').exists())")
        result = subprocess.run([sys.executable, '-c', code], cwd=self.root, env=self.env, capture_output=True, text=True)
        self.assertIn('moved', result.stdout, result.stderr)
        self.assertEqual(result.stdout.split()[-2:], ['True', 'False'])

    def test_recorded_limits_hold_for_release_commands(self):
        self.make(approve=False, behave='reply = PASS')
        (self.root / 'lab').write_text('#!/bin/sh\n')
        (self.root / 'automation/live_smoke.py').write_text(
            "import json, sys\nrow = dict(result='unavailable', provider='claude', retry_after=600)\n"
            "names = 'live_codex_implements live_claude_implements live_codex_reviews live_claude_reviews'.split()\n"
            "open(sys.argv[1], 'w').write(json.dumps(dict.fromkeys(names, row)))\nprint('AWAY', sys.argv[2:])\n")
        self.commit('stub')
        self.sql(f'UPDATE providers SET until={time.time() + 900} WHERE name="codex"')
        self.assertIn("AWAY ['codex']", self.lab('verify', '0').stdout)
        self.assertFalse(self.status()['providers']['claude']['available'])  # the limit met during the run is recorded
        self.commit('evidence')
        for name in ('codex', 'claude'):
            self.assertIn(f'{name} is at its limit', self.lab('review', '0', '--by', name, ok=False).stderr)
        self.assertEqual(self.calls(), [])

    def test_live_checks_that_answer_clear_the_strikes(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')  # the stub below would break the copied tests
        (self.root / 'automation/live_smoke.py').write_text(
            "import json, sys\nnames = 'live_codex_implements live_claude_implements live_codex_reviews live_claude_reviews'.split()\n"
            "open(sys.argv[1], 'w').write(json.dumps(dict.fromkeys(names, dict(result='pass'))))\n")
        self.commit('stub')
        self.sql('UPDATE providers SET strikes=2')
        self.lab('verify', '0')
        self.assertEqual(self.sql('SELECT name, strikes FROM providers ORDER BY name'), [('claude', 0), ('codex', 0)])

    def test_live_checks_with_a_wrong_answer_still_clear_the_strikes(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        (self.root / 'automation/live_smoke.py').write_text(
            "import json, sys\nrows = dict.fromkeys('live_claude_implements live_claude_reviews'.split(), dict(result='pass'))\n"
            "rows.update(dict.fromkeys('live_codex_implements live_codex_reviews'.split(), dict(result='fail', answered=True)))\n"
            "open(sys.argv[1], 'w').write(json.dumps(rows))\n")
        self.commit('stub')
        self.sql('UPDATE providers SET strikes=11')  # one short of a block
        self.lab('verify', '0', ok=False)
        # codex answered, though wrongly, so its old series of limits is over
        self.assertEqual(self.sql('SELECT name, strikes FROM providers ORDER BY name'), [('claude', 0), ('codex', 0)])

    def test_a_failure_without_an_answer_keeps_the_strikes(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        (self.root / 'automation/live_smoke.py').write_text(
            "import json, sys\nrows = dict.fromkeys('live_claude_implements live_claude_reviews'.split(), dict(result='pass'))\n"
            "rows.update(dict.fromkeys('live_codex_implements live_codex_reviews'.split(), dict(result='fail')))\n"
            "open(sys.argv[1], 'w').write(json.dumps(rows))\n")
        self.commit('stub')
        self.sql('UPDATE providers SET strikes=3')
        self.lab('verify', '0', ok=False)
        self.assertEqual(self.sql('SELECT name, strikes FROM providers ORDER BY name'), [('claude', 0), ('codex', 3)])

    def test_a_limit_after_an_answer_starts_a_new_series(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        (self.root / 'automation/live_smoke.py').write_text(
            "import json, sys\nrows = dict.fromkeys('live_codex_implements live_claude_implements live_claude_reviews'.split(), dict(result='pass'))\n"
            "rows['live_codex_reviews'] = dict(result='unavailable', provider='codex', retry_after=600)\n"
            "open(sys.argv[1], 'w').write(json.dumps(rows))\n")
        self.commit('stub')
        self.sql('UPDATE providers SET strikes=11')  # one short of a block
        self.lab('verify', '0')  # an unavailable check is not a failed one
        # codex answered its first check, so its limit is the first of a new series and nothing is blocked
        self.assertEqual(self.sql('SELECT name, strikes FROM providers ORDER BY name'), [('claude', 0), ('codex', 1)])
        self.assertNotEqual(self.status()['mode'], 'blocked')
        self.assertFalse(self.status()['providers']['codex']['available'])

    def test_restored_evidence_does_not_undo_a_failed_review(self):
        self.make(approve=False, behave="reply = fail('defect')")
        self.evidence(0)
        self.lab('review', '0', '--by', 'codex')
        self.git('checkout', '--', '.')
        self.assertIn('review of this code by codex did not pass', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)
        self.behave('reply = PASS')
        self.lab('review', '0', '--by', 'codex')
        self.commit('review')
        self.lab('approve', '0', say='APPROVE M0')

    def test_gate_is_checked_again_after_the_answer(self):
        self.make(approve=False)
        self.evidence(0)
        before = self.git('rev-parse', '--abbrev-ref', 'HEAD')
        for change, undo in ((('checkout', '-q', '-b', 'other'), ('checkout', '-q', before)), (('commit', '-q', '--allow-empty', '-m', 'x'), ('reset', '-q', '--hard', 'HEAD~1'))):
            with self.subTest(change=change):
                master, slave = pty.openpty()
                asking = subprocess.Popen([sys.executable, 'automation/control.py', 'approve', '0'], cwd=self.root, env=self.env, stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(asking.stdout.read(4), b'Type')  # the question is open
                self.git(*change)
                os.write(master, b'APPROVE M0\n')
                asking.communicate(timeout=60)
                self.assertNotEqual(asking.returncode, 0)
                self.git(*undo)
                self.assertEqual(self.status()['milestone'], 0)
                os.close(slave)
                os.close(master)
        self.lab('approve', '0', say='APPROVE M0')

    def test_pass_that_could_not_be_stored_keeps_the_earlier_rejection(self):
        self.make(approve=False, behave="reply = fail('defect')")
        self.evidence(0)
        self.lab('review', '0', '--by', 'codex')
        self.git('checkout', '--', '.')
        reviewed = self.git('rev-parse', 'HEAD')
        # The branch moves during the next review, so its PASS is refused.
        self.behave(f"import subprocess; subprocess.run(['git', '-C', {str(self.root)!r}, 'commit', '-q', '--allow-empty', '-m', 'owner'], check=True); reply = PASS")
        self.assertIn('moved', self.lab('review', '0', '--by', 'codex', ok=False).stderr)
        self.git('reset', '-q', '--hard', reviewed)
        self.assertIn('review of this code by codex did not pass', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_killed_verification_fails_its_checks_and_leaves_nothing_running(self):
        self.make(approve=False)
        (self.root / 'lab').write_text('#!/bin/sh\n')
        mark = self.bin / 'live-pid'
        (self.root / 'automation/live_smoke.py').write_text(
            f"import os, time; open({str(mark)!r}, 'w').write(str(os.getpid())); os.kill(os.getppid(), 9); time.sleep(60)")
        self.commit('stub')
        self.evidence(0)
        self.lab('verify', '0', ok=False)
        checks = json.loads((self.root / 'docs/agent/evidence/m0.json').read_text())['checks']
        self.assertEqual({v['result'] for k, v in checks.items() if k.startswith('live')}, {'fail'})
        pid = int(mark.read_text())
        self.assertNotEqual(processes.started(pid), '')
        self.lab('start', ok=None)
        self.assertEqual(processes.started(pid), '')

    def test_unreviewed_commit_after_the_last_task_closes_the_gate(self):
        self.make()
        self.lab('start')
        self.evidence(1)
        (self.root / 'src/sneak').write_text('x')
        self.commit('unreviewed')
        self.assertIn('different code', self.lab('approve', '1', say='APPROVE M1', ok=False).stderr)

    def test_missing_provider_review_must_be_accepted_by_name(self):
        self.make(approve=False)
        self.evidence(0, reviews=('claude',), checks=dict(live_codex_implements=dict(result='unavailable', provider='codex')))
        self.lab('approve', '0', say='APPROVE M0', ok=False)
        self.lab('approve', '0', say='APPROVE M0 WITHOUT CODEX REVIEW')
        self.assertEqual(self.status()['milestone'], 1)

    def test_failed_check_or_review_closes_the_gate(self):
        self.make(approve=False)
        self.evidence(0, checks=dict(tests=dict(result='fail')))
        self.assertIn('check tests is fail', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_evidence_without_any_review_closes_the_gate(self):
        self.make(approve=False)
        self.evidence(0, reviews=())
        self.assertIn('no independent review', self.lab('approve', '0', say='APPROVE M0', ok=False).stderr)

    def test_every_gate_needs_the_local_coordinator_tests(self):
        self.make()
        self.lab('start')
        self.evidence(1, checks={'tests': {'result': 'fail'}})
        self.assertIn('check tests is fail', self.lab('approve', '1', say='APPROVE M1', ok=False).stderr)
        self.evidence(1)
        self.lab('approve', '1', say='APPROVE M1')
        self.assertEqual(self.status()['milestone'], 2)

    def test_milestone_number_alone_does_not_open_a_gate(self):
        self.make(task('T1'), task('N1', 2, deps=['T1']))
        self.lab('start')
        before = len(self.calls())
        self.sql('UPDATE scheduler SET milestone=2')
        self.assertIn('no recorded owner approval', self.lab('service', ok=False).stderr)
        self.assertEqual(len(self.calls()), before)

    @unittest.skipUnless(sys.platform == 'darwin', 'verification is sandboxed on macOS')
    def test_milestone_verification_is_confined_too(self):
        # The stand-in for ./lab test records its options and passes.
        self.make(files={'lab': '#!/bin/sh\necho "network $LAB_TEST_NETWORK launchd $LAB_TEST_LAUNCHD"\n'})
        home = self.root.parent / 'home'  # stands in for the owner's
        home.mkdir()
        (home / 'decoy').write_text('decoy')
        self.env['HOME'] = str(home)
        (self.root / 'scripts').mkdir()
        (self.root / 'scripts/verify-milestone').write_text(
            f'cat {home}/decoy && echo HOME-OPEN || echo HOME-CLOSED\ncat {self.root}/.git/chess-lab/queue.sqlite >/dev/null && echo STATE-OPEN || echo STATE-CLOSED\necho "SKIPPED [1] tests/integration/test_optional_adapters.py:182: LCZero or its network is not installed"\necho "== 3 passed, 1 skipped in 2 s"\nexit 7\n')
        for name, text in {'apps/api/requirements.lock': '', 'apps/web/package.json': '{"name":"x","version":"1.0.0"}',
                           'apps/web/package-lock.json': '{"name":"x","version":"1.0.0","lockfileVersion":3,"packages":{"":{"name":"x","version":"1.0.0"}}}'}.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        self.commit('milestone script')
        result = self.lab('verify', '1', ok=False)
        self.assertIn('HOME-CLOSED', result.stdout)
        self.assertIn('STATE-CLOSED', result.stdout)
        checks = json.loads((self.root / 'docs/agent/evidence/m1.json').read_text())['checks']
        self.assertEqual({k: v['result'] for k, v in checks.items()}, {'tests': 'pass', 'milestone': 'fail'})
        # A killed run could leave a launchd job behind, so that test stays with the owner.
        self.assertIn('network 1 launchd 0', result.stdout)
        self.assertEqual((checks['milestone']['exit'], checks['tests']['exit']), (7, 0))
        # The script and what it prints are written by agents, and this file goes into Git.
        self.assertEqual(checks['milestone']['output'], '3 passed, 1 skipped')
        # Which tests were skipped, and why, is kept: an unavailable integration is never taken for a verified one.
        self.assertEqual(checks['milestone']['skipped'], ['tests/integration/test_optional_adapters.py:182: LCZero or its network is not installed'])

    @unittest.skipUnless(sys.platform == 'darwin', 'verification is sandboxed on macOS')
    def test_candidate_code_cannot_reach_coordinator_state(self):
        attack = ('import os,pathlib,sqlite3,subprocess,sys\n'
                  'state = sys.argv[1]\n'
                  'try:\n    open(state + "/queue.sqlite", "rb").read(1); sys.exit(1)\nexcept PermissionError: pass\n'
                  'try:\n    db = sqlite3.connect(state + "/queue.sqlite"); db.execute("UPDATE scheduler SET milestone=2"); db.commit(); sys.exit(2)\nexcept sqlite3.Error: pass\n'
                  'try:\n    open(state + "/new", "w"); sys.exit(3)\nexcept PermissionError: pass\n')
        self.make(behave=f"reply = PASS if role == 'review' else edit(src__answer='1', src__t={attack!r})")
        tasks = [task('T1', verify=[sys.executable, 'src/t', str(self.root / '.git/chess-lab')]), task('N1', 2, deps=['T1'])]
        (self.root / 'docs/agent/tasks.json').write_text(json.dumps(tasks))
        self.commit('plan')
        self.lab('start')
        self.assertIn('T1', self.status()['completed'], self.lab('logs').stdout)
        self.assertEqual(self.status()['milestone'], 1)


class AnswerTest(Project):
    def test_a_rejection_is_an_answer_and_ends_a_series_of_limits(self):
        self.make(task('T1'), task('N1', 2, deps=['T1']), behave="reply = fail('defect') if role == 'review' else edit(src__answer=str(n))")
        self.sql('UPDATE providers SET strikes=5')
        self.lab('start')
        self.assertIn('codex', ' '.join(self.calls()))
        self.assertEqual(self.sql('SELECT name, strikes FROM providers ORDER BY name'), [('claude', 0), ('codex', 0)])


class HiddenTest(Project):
    """Every confined run hides the owner's checkout and the coordinator's state.

    The projects of the other tests lie in a temporary folder that the sandbox closes anyway, so they would still pass
    if a caller stopped hiding these two. Here each caller is watched directly.
    """

    def test_tasks_hide_the_checkout_and_state_from_verification_and_locks(self):
        self.make(task('T1', scope=['src', 'apps'], generate_locks=['python']))
        state = (self.root / '.git/chess-lab').resolve()
        seen = []
        replies = iter([dict(files=[dict(path='src/answer', content='1'), dict(path='apps/api/requirements.in', content='')], summary=''),
                        dict(verdict='PASS', findings=[])])
        def verify(tree, sha, command, kinds, cache, hidden, *rest, **options):
            seen.append(('verify', hidden))
            return 0, 'ok'
        def lock(kind, tree, cache, hidden, registry=None):
            seen.append(('lock', hidden))
            return ''
        with mock.patch.object(worker.sandbox, 'verify', verify), mock.patch.object(worker.sandbox, 'generate_lock', lock), \
                mock.patch.object(worker.providers, 'invoke', lambda *args, **options: next(replies)):
            point = worker.execute(self.root, task('T1', scope=['src', 'apps'], generate_locks=['python']), state, 1)
        self.assertEqual(point['phase'], 'accepted')
        self.assertEqual([name for name, _ in seen], ['lock', 'verify'])
        for name, hidden in seen:
            self.assertTrue({self.root.resolve(), state} <= {Path(p).resolve() for p in hidden}, name)

    def test_milestone_checks_hide_the_checkout_and_state(self):
        self.make()
        state = (self.root / '.git/chess-lab').resolve()
        seen = []
        def verify(tree, sha, command, kinds, cache, hidden, *rest, **options):
            seen.append(hidden)
            return 0, '== 1 passed in 1 s'
        @contextmanager
        def checkout(*args):
            yield self.root
        with mock.patch.object(control, 'ROOT', self.root), mock.patch.object(control, 'checkout', checkout), \
                mock.patch.object(control.processes, 'run', lambda *args, **options: (0, '', '')), \
                mock.patch.object(control.evidence, 'store', lambda *args, **options: {}), mock.patch.object(control.sandbox, 'verify', verify):
            control.collect(None, 1, state, 'HEAD', None)
        self.assertEqual(len(seen), 1)
        self.assertTrue({self.root.resolve(), state} <= {Path(p).resolve() for p in seen[0]})


class EnvironmentTest(Project):
    def test_provider_keys_never_reach_children(self):
        self.make(task(verify=['sh', '-c', 'test -z "$ANTHROPIC_API_KEY$OPENAI_API_KEY$ANTHROPIC_BASE_URL"']),
                  behave="assert not any('API_KEY' in k or 'BASE_URL' in k for k in os.environ)\n" + GOOD)
        self.env.update(ANTHROPIC_API_KEY='x', OPENAI_API_KEY='y', ANTHROPIC_BASE_URL='z')
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])

    def test_git_variables_cannot_redirect_the_coordinator(self):
        self.make()
        other = self.root.parent / 'other'
        subprocess.run(['git', 'init', '-q', str(other)], check=True)
        self.env.update(GIT_DIR=str(other / '.git'), GIT_WORK_TREE=str(other))
        self.assertEqual(self.status()['branch'], 'work-branch')
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])
        self.assertFalse((other / '.git/chess-lab').exists())

    def test_no_git_settings_file_of_the_owner_is_written(self):
        self.make()
        owners = self.root.parent / 'owner-settings'
        owners.write_text('[user]\n\tname = Owner\n')
        code = ('import sys; sys.path.insert(0, "tests/automation"); import support, subprocess, live_smoke, tempfile; '
                'live_smoke.fixture(tempfile.mkdtemp(dir=sys.argv[1]))')
        subprocess.run([sys.executable, '-c', code, str(self.root.parent)], cwd=self.root, env={**self.env, 'GIT_CONFIG': str(owners)}, check=True, capture_output=True)
        self.env['GIT_CONFIG'] = str(owners)
        self.lab('start')
        self.assertEqual(owners.read_text(), '[user]\n\tname = Owner\n')

    def test_git_hooks_never_run(self):
        self.make()
        mark = self.root.parent / 'hook-ran'
        hooks = self.root.parent / 'hooks'
        hooks.mkdir()
        for name in ('pre-commit', 'post-checkout', 'post-commit', 'post-merge', 'reference-transaction'):
            (hooks / name).write_text(f'#!/bin/sh\necho {name} >> {mark}\n')
            (hooks / name).chmod(0o755)
        self.git('config', 'core.hooksPath', str(hooks))
        # An alias such as `git -c core.hooksPath=... lab` hands its options on, and they outrank ours.
        self.env['GIT_CONFIG_PARAMETERS'] = f"'core.hooksPath'='{hooks}'"
        self.lab('start')
        self.assertIn('T1', self.status()['completed'])
        self.assertFalse(mark.exists(), mark.read_text() if mark.exists() else '')

    def test_state_is_private(self):
        self.make()
        state = self.root / '.git/chess-lab'
        self.assertEqual(state.stat().st_mode & 0o077, 0)
        self.assertEqual((state / 'queue.sqlite').stat().st_mode & 0o077, 0)


if __name__ == '__main__':
    unittest.main()
