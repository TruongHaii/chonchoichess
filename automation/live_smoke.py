"""Exercise the real subscription CLIs on disposable repositories. Uses normal quota.

Prints one RESULT line per check: pass, fail, or unavailable when a provider it needs is limited.
"""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'automation'))
import processes
import providers
import worker

# The fixtures use no Git settings of the owner, such as commit signing or a template folder.
OWN_GIT = dict(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_TEMPLATE_DIR='')

TASK = dict(dependencies=[], scope=['src', 'tests'], verify=['python3', '-m', 'unittest', 'discover', '-s', 'tests', '-t', '.'],
            acceptance='src/clamp.py defines clamp(x, lo, hi) that returns x limited to [lo, hi] and raises ValueError when lo > hi. '
                       'tests/test_clamp.py uses unittest to cover both bounds, an inside value and the error.')
GOOD = {'src/clamp.py': 'def clamp(x, lo, hi):\n    if lo > hi:\n        raise ValueError("lo must not exceed hi")\n    return max(lo, min(x, hi))\n',
        'tests/test_clamp.py': 'import unittest\n\nfrom src.clamp import clamp\n\n\nclass ClampTest(unittest.TestCase):\n'
                               '    def test_below(self):\n        self.assertEqual(clamp(-1, 0, 10), 0)\n\n    def test_above(self):\n        self.assertEqual(clamp(11, 0, 10), 10)\n\n'
                               '    def test_inside(self):\n        self.assertEqual(clamp(5, 0, 10), 5)\n\n    def test_reversed(self):\n        with self.assertRaises(ValueError):\n            clamp(5, 10, 0)\n'}
BAD = {**GOOD, 'src/clamp.py': 'def clamp(x, lo, hi):\n    return max(lo, min(x, hi))\n'}
REVIEWS = 5


def fixture(folder, files=None):
    repo = Path(folder).resolve() / 'fixture'
    repo.mkdir()
    git = lambda *a: subprocess.run(['git', *a], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    git('init', '-q')
    git('config', 'user.name', 'Bootstrap Fixture')
    git('config', 'user.email', 'fixture@example.invalid')
    (repo / 'CHESS_POSITION_LAB_MASTER_SPEC.md').write_text('Disposable integration fixture. Fulfill only the assigned task.\n')
    for name in ('src', 'tests'):  # unittest before Python 3.13 finds tests only in regular packages
        (repo / name).mkdir()
        (repo / name / '__init__.py').touch()
    git('add', '.')
    git('commit', '-qm', 'fixture')
    base = git('rev-parse', 'HEAD')
    if files:
        worker.apply_files(repo, files, ['src', 'tests'])
        git('add', '.')
        git('commit', '-qm', 'candidate')
    return repo, base, git('rev-parse', 'HEAD')


def implement(provider, limited=None):
    """`limited` holds the limit of each provider that is known to be away. Such a provider is not called again."""
    with tempfile.TemporaryDirectory(prefix='chess-live-') as temp:
        repo, _, _ = fixture(temp)
        state = repo / '.git/chess-lab'
        away = next(iter((limited or {}).values()), None)
        attempt, online = 1, (provider,) if away else providers.PROVIDERS
        while attempt <= 3:
            try:
                point = worker.execute(repo, dict(TASK, id='M0-live', owner=provider), state, attempt, online)
            except providers.Quota as error:
                if error.provider == provider:
                    raise
                online, away = (provider,), error  # the same provider reviews in a fresh session
                if limited is not None:
                    limited[error.provider] = error  # reported and not called again, whatever the repairs give
                continue
            except RuntimeError as error:
                print(f'{provider} attempt {attempt}: {str(error)[:400]}', flush=True)
                attempt += 1
                continue
            print(f"{provider} implemented {point['candidate'][:12]} on attempt {attempt}. Reviewed by {point['reviewer']}", flush=True)
            if away:
                raise away  # the fallback works, but this was no cross-provider round trip
            return True
    return False


def review(provider, limited=None):
    """Correct code must pass every time. Code that misses an acceptance criterion must fail."""
    with tempfile.TemporaryDirectory(prefix='chess-live-') as temp:
        for number, files in enumerate([GOOD] * REVIEWS + [BAD]):
            folder = Path(temp) / str(number)
            folder.mkdir()
            repo, base, sha = fixture(folder, files)
            answer = worker.review(repo, folder, sha, base, f"Acceptance: {TASK['acceptance']}", provider, processes.Registry(folder / 'child.json'))
            print(f"{provider} review of {'incomplete' if files is BAD else 'correct'} code: {json.dumps(answer)[:500]}", flush=True)
            if answer['verdict'] != ('FAIL' if files is BAD else 'PASS'):
                return False  # decided now, so a later limit cannot turn it into `unavailable`
        return True


def main():
    os.environ.update(OWN_GIT)
    results, limited = {}, {name: providers.Quota(name) for name in sys.argv[2:]}
    known = set(limited)
    for provider in providers.PROVIDERS:
        for name, check in ((f'live_{provider}_implements', implement), (f'live_{provider}_reviews', review)):
            try:
                if provider in limited:
                    raise limited[provider]
                passed = check(provider, limited)
                # The provider answered, rightly or not: a wrong verdict ends a series of limits as much as a right one.
                row = dict(result='pass') if passed else dict(result='fail', answered=True)
            except providers.Quota as error:
                limited[error.provider] = error
                row = dict(result='unavailable', provider=error.provider, retry_after=error.retry_after)
                print(f'{error}. Retry after {error.retry_after} seconds')
            except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
                row = dict(result='fail')
                print(f'{provider}: {error}')
            print(f"RESULT {name} {row['result']}", flush=True)
            results[name] = row
            # A limit met while covering for the other provider has no check of its own, so it gets a row here.
            met = {f'limit_{p}': dict(result='unavailable', provider=p, retry_after=e.retry_after)
                   for p, e in limited.items() if p not in known and all(r.get('provider') != p for r in results.values())}
            if len(sys.argv) > 1:  # a separate file, because printed diagnostics could imitate a result
                Path(sys.argv[1]).write_text(json.dumps({**results, **met}))


if __name__ == '__main__':
    main()
