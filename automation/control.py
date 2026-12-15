"""Serial, crash-recoverable milestone coordinator. All state is local."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

import evidence
import processes
from providers import DEFAULT_WAIT, MAX_WAIT, OTHER, PROVIDERS, Quota
import sandbox
import worker

ROOT = Path(__file__).resolve().parents[1]
LAST = 5               # the last product milestone (5: the public site, docs/agent/M5-PLAN.md)
MAX_ATTEMPTS = 3       # rejected candidates
MAX_PROVIDER_ERRORS = 3  # consecutive CLI failures that are not limits
MAX_REOPENED = 3       # late rejections of one integrated task
MAX_CRASHES = 3        # runs that never reported a result
MAX_LIMITS = 12          # consecutive limits of one provider without a single answer
CHECKS = {0: ('tests', 'live_codex_implements', 'live_claude_implements', 'live_codex_reviews', 'live_claude_reviews')}
COMPLETED = 'docs/agent/completed.json'


def required(n):
    """Checks of a gate. All run on this machine, and the coordinator's own tests count every time."""
    return CHECKS.get(n, ('tests', 'milestone'))


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True, stderr=subprocess.PIPE).strip()


def tasks():
    return json.loads((ROOT / 'docs/agent/tasks.json').read_text())


def state_dir():
    return (ROOT / git('rev-parse', '--git-common-dir')).resolve() / 'chess-lab'


def database(state):
    db = sqlite3.connect(state / 'queue.sqlite', timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS scheduler(id INTEGER PRIMARY KEY CHECK(id=1),
        milestone INTEGER, mode TEXT, wake REAL, branch TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, base TEXT, attempt INTEGER, phase TEXT, candidate TEXT);
    CREATE TABLE IF NOT EXISTS events(ts TEXT DEFAULT CURRENT_TIMESTAMP, message TEXT);
    CREATE TABLE IF NOT EXISTS approvals(milestone INTEGER PRIMARY KEY, revision TEXT, ts TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS providers(name TEXT PRIMARY KEY, until REAL NOT NULL DEFAULT 0, strikes INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS owed(task TEXT PRIMARY KEY, base TEXT, revision TEXT, reviewer TEXT);
    """)
    for table, column, kind in (('scheduler', 'starts', 'INTEGER NOT NULL DEFAULT 0'), ('jobs', 'errors', 'INTEGER NOT NULL DEFAULT 0'), ('jobs', 'reopened', 'INTEGER NOT NULL DEFAULT 0'), ('jobs', 'rejected', 'TEXT'),
                                ('owed', 'errors', 'INTEGER NOT NULL DEFAULT 0'),
                                ('scheduler', 'problem', "TEXT NOT NULL DEFAULT ''"), ('scheduler', 'ticked', 'REAL NOT NULL DEFAULT 0'), ('scheduler', 'service', "TEXT NOT NULL DEFAULT ''")):
        if column not in {row['name'] for row in db.execute(f'PRAGMA table_info({table})')}:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {kind}')
    with db:
        db.executemany('INSERT OR IGNORE INTO providers(name) VALUES(?)', [(p,) for p in PROVIDERS])
    return db


def brief(error):
    """Errors can quote agent or test output. Redact first: a cut credential no longer looks like one."""
    return worker.redact(str(error))[:240]


def record(db, message):
    db.execute('INSERT INTO events(message) VALUES (?)', (message,))


def block(db, reason):
    db.execute("UPDATE scheduler SET mode='blocked',problem=?", (reason,))
    record(db, 'Blocked: ' + reason)


def contains(head, revision):
    return not subprocess.run(['git', 'merge-base', '--is-ancestor', revision, head], cwd=ROOT, capture_output=True).returncode


def recorded_completions(jobs=()):
    """Tasks finished outside the queue, committed by the integrator with their evidence."""
    # A late review rejected everything up to this commit. Only a newer completion counts again.
    stale = {r['id']: r['rejected'] for r in jobs if r['rejected']}
    result = subprocess.run(['git', 'show', 'HEAD:' + COMPLETED], cwd=ROOT, capture_output=True, text=True)
    rows = json.loads(result.stdout) if not result.returncode else {}
    return {key: row['commit'] for key, row in rows.items() if key not in stale or not contains(stale[key], row['commit'])}


def status(db):
    row = db.execute('SELECT * FROM scheduler').fetchone()
    if row is None:
        raise ValueError('Run ./lab setup on the integration branch first')
    result = dict(row)
    rows = [dict(r) for r in db.execute('SELECT * FROM jobs ORDER BY rowid')]
    result.update(completed={**recorded_completions(rows), **{r['id']: r['candidate'] for r in rows if r['phase'] == 'done'}}, jobs=rows,
                  providers={r['name']: dict(available=r['until'] <= time.time(), until=r['until']) for r in db.execute('SELECT * FROM providers')},
                  cross_reviews_owed={r['task']: r['reviewer'] for r in db.execute('SELECT * FROM owed')},
                  approvals={r['milestone']: r['revision'] for r in db.execute('SELECT * FROM approvals')})
    return result


def require_ready(s):
    if git('symbolic-ref', '--short', 'HEAD') != s['branch']:
        raise ValueError(f"Check out the integration branch {s['branch']}")
    if git('status', '--porcelain'):
        raise ValueError('The integration checkout has uncommitted changes')
    for name, revision in [*s['completed'].items(), *((f'approved M{n}', r) for n, r in s['approvals'].items())]:
        if not contains('HEAD', revision):
            raise ValueError(f'Restore the revision of {name} before proceeding')


def provider_limited(db, error):
    """Mark one provider away. Work continues with the other, or sleeps until the first reset."""
    row = db.execute('SELECT * FROM providers WHERE name=?', (error.provider,)).fetchone()
    wait = error.retry_after if error.retry_after is not None else DEFAULT_WAIT * min(2 ** row['strikes'], 6)
    wait = min(max(wait + 60, 120), MAX_WAIT)
    db.execute('UPDATE providers SET until=?,strikes=strikes+1 WHERE name=?', (time.time() + wait, error.provider))
    record(db, f'{error}. Next try in {round(wait / 60)} minutes')
    if row['strikes'] + 1 >= MAX_LIMITS:
        block(db, f'{error}, {MAX_LIMITS} times in a row')
        db.execute('UPDATE providers SET strikes=0 WHERE name=?', (error.provider,))


def available(db):
    return [r['name'] for r in db.execute('SELECT name FROM providers WHERE until<=?', (time.time(),))]


def answered(db, *names):
    db.executemany('UPDATE providers SET strikes=0 WHERE name=?', [(n,) for n in names if n])


@contextlib.contextmanager
def counted(db):
    """A run that dies here leaves its start on record, so crash loops are finite."""
    with db:
        db.execute('UPDATE scheduler SET starts=starts+1')
    try:
        yield
    finally:
        with db:
            db.execute('UPDATE scheduler SET starts=0')


def next_owed(db, online):
    return next((r for r in db.execute("SELECT * FROM owed WHERE task IN (SELECT id FROM jobs WHERE phase='done') ORDER BY rowid") if r['reviewer'] in online), None)


def settle_owed(db, state, row):
    """A returning provider reviews what was accepted without it. Findings reopen the task."""
    task = next(t for t in tasks() if t['id'] == row['task'])
    directory = state / 'workers' / row['task']
    directory.mkdir(parents=True, exist_ok=True)
    pointer = directory / 'checkpoint.json'
    point = json.loads(pointer.read_text()) if pointer.exists() else {}
    if point.get('rejected') == row['revision']:
        answer = None  # a crash came between saving the rejection and recording it. It stands without asking again
    else:
        with counted(db):
            answer = worker.review(ROOT, directory, row['revision'], row['base'], 'This commit is already integrated. '
                                   + worker.brief(task, point if point.get('candidate') == row['revision'] else {}),
                                   row['reviewer'], processes.Registry(state / 'child.json'))
        if answer['verdict'] != 'PASS':
            worker.save(pointer, dict(late='- ' + '\n- '.join(answer['findings']), rejected=row['revision']))
    with db:
        answered(db, row['reviewer'])
        db.execute('DELETE FROM owed WHERE task=?', (row['task'],))
        if answer and answer['verdict'] == 'PASS':
            record(db, f"{row['task']} cross-reviewed by {row['reviewer']}")
        else:
            db.execute("UPDATE jobs SET phase='working',attempt=1,errors=0,reopened=reopened+1,base=?1,rejected=?1,candidate=NULL WHERE id=?2", (git('rev-parse', 'HEAD'), row['task']))
            record(db, f"{row['task']} reopened by late {row['reviewer']} review")
            # Earlier milestones are covered by the next approval. After the last one there is none, so M4 opens again.
            if db.execute('SELECT milestone FROM scheduler').fetchone()[0] > LAST:
                db.execute('UPDATE scheduler SET milestone=?', (LAST,))
                db.execute('DELETE FROM approvals WHERE milestone=?', (LAST,))
                record(db, f'M{LAST} needs a new owner approval because its code changes')
            # Each reopening grants a fresh repair budget, so the number of reopenings is bounded too.
            if db.execute('SELECT reopened FROM jobs WHERE id=?', (row['task'],)).fetchone()[0] >= MAX_REOPENED:
                block(db, f"{row['task']} was reopened {MAX_REOPENED} times by late reviews")


def tick(db, state):
    s = status(db)
    if s['mode'] == 'quota' and time.time() >= s['wake']:
        with db:
            db.execute("UPDATE scheduler SET mode='ready',wake=0 WHERE mode='quota'")
        return True
    # After M4 is approved (5) only owed reviews and what they reopen are left.
    if s['mode'] != 'ready' or not 1 <= s['milestone'] <= LAST + 1:
        return False
    if s['milestone'] - 1 not in s['approvals']:
        raise ValueError(f"M{s['milestone'] - 1} has no recorded owner approval")
    require_ready(s)
    online = available(db)
    if not online:
        with db:
            wake = db.execute('SELECT MIN(until) FROM providers').fetchone()[0]
            db.execute("UPDATE scheduler SET mode='quota',wake=? WHERE mode='ready'", (wake,))
        return False
    if s['starts'] >= MAX_CRASHES:
        with db:
            block(db, f'Interrupted {MAX_CRASHES} times without a result')
        return False
    owed = next_owed(db, online)
    try:
        if owed:
            settle_owed(db, state, owed)
            return True
    except Quota as error:
        with db:
            provider_limited(db, error)
        return True
    except Exception as error:  # every failure must spend a budget, whatever its type
        with db:
            record(db, f'Late cross-review failed: {type(error).__name__}: {brief(error)}')
            db.execute('UPDATE owed SET errors=errors+1 WHERE task=?', (owed['task'],))
            if owed['errors'] + 1 >= MAX_PROVIDER_ERRORS:
                block(db, f'Late cross-review failed: {brief(error)}')
        return True
    # Earlier milestones only return here when a late review reopened one of their tasks.
    group = [t for t in tasks() if t['milestone'] <= s['milestone'] and t['id'] not in s['completed']]
    if not group:
        return False
    task = next((t for t in group if set(t['dependencies']) <= s['completed'].keys()), None)
    if task is None:
        raise ValueError('Dependency graph has no eligible task')
    key, head = task['id'], git('rev-parse', 'HEAD')
    with db:
        db.execute("INSERT OR IGNORE INTO jobs(id,base,attempt,phase) VALUES(?,?,1,'working')", (key, head))
    job = db.execute('SELECT * FROM jobs WHERE id=?', (key,)).fetchone()
    # After a crash between merge and record, the owner may have committed on top of the candidate.
    integrated = job['phase'] == 'verified' and contains(head, job['candidate'])
    if integrated or job['phase'] == 'verified' and head == job['base']:
        if not integrated:
            try:
                git('merge', '--ff-only', job['candidate'])
            except subprocess.CalledProcessError as error:
                # One try per run, so a short Git operation by the owner can finish. Then the queue blocks.
                with db:
                    db.execute('UPDATE jobs SET errors=errors+1 WHERE id=?', (key,))
                    if job['errors'] + 1 >= MAX_PROVIDER_ERRORS:
                        block(db, f'{key} could not be integrated: {brief(error)}')
                raise
        with db:
            db.execute("UPDATE jobs SET phase='done',errors=0 WHERE id=?", (key,))
            record(db, f"{key} verified and integrated {job['candidate']}")
        return True
    if head != job['base']:
        # The owner advanced the branch. The task restarts on the new base with its feedback kept.
        with db:
            db.execute("UPDATE jobs SET base=?,attempt=1,phase='working',candidate=NULL WHERE id=?", (head, key))
            db.execute('DELETE FROM owed WHERE task=?', (key,))
            record(db, f'{key} restarted on {head[:12]} because the integration branch moved')
        return True
    try:
        with counted(db):
            point = worker.execute(ROOT, task, state, job['attempt'], online, lambda: status(db)['mode'] != 'ready')
    except worker.Paused as stage:
        with db:
            record(db, f'{key} waits {stage}')
        return True
    except Quota as error:
        with db:
            provider_limited(db, error)
        return True
    except Exception as error:  # every failure must spend a budget, whatever its type
        # Only a rejected candidate spends the repair budget. Both budgets are finite.
        column, budget = ('attempt', MAX_ATTEMPTS) if isinstance(error, worker.Candidate) else ('errors', MAX_PROVIDER_ERRORS)
        used = job['attempt'] if column == 'attempt' else job['errors'] + 1
        with db:
            answered(db, *getattr(error, 'answered', ()))  # a rejection or a refused edit is still an answer
            record(db, f'{key} {column} {used} failed: {type(error).__name__}: {brief(error)}')
            if used >= budget:
                block(db, f'{key}: {brief(error)}')
            else:
                db.execute(f'UPDATE jobs SET {column}={column}+1 WHERE id=?', (key,))
        return True
    with db:
        answered(db, point['implementer'], point['reviewer'])
        db.execute("UPDATE jobs SET phase='verified',errors=0,candidate=? WHERE id=?", (point['candidate'], key))
        if point['reviewer'] == point['implementer']:
            db.execute('INSERT OR REPLACE INTO owed(task,base,revision,reviewer) VALUES(?,?,?,?)', (key, point['base'], point['candidate'], OTHER[point['implementer']]))
            record(db, f"{key} covered by {point['implementer']} alone. {OTHER[point['implementer']]} review is owed")
    return True


def confirm(phrase):
    if not sys.stdin.isatty() or input(f'Type {phrase}: ') != phrase:
        raise ValueError(f'Owner confirmation required: {phrase}')


def gate(db, n):
    """Raise unless milestone n is ready. Returns the phrase the owner must type."""
    s = status(db)
    require_ready(s)
    if n:
        open_tasks = [t['id'] for t in tasks() if t['milestone'] <= n and t['id'] not in s['completed']]  # late reviews reopen earlier ones
        if open_tasks:
            raise ValueError(f'Open tasks: {", ".join(open_tasks)}')
    # Restoring an older evidence file does not undo a later run of the same code that failed or never ended.
    if unproven(n).exists():
        raise ValueError(f'Gate closed: the last verification of this code did not pass. Run: ./lab verify {n}')
    if names := [p for p in PROVIDERS if rejected(n, p).exists()]:
        raise ValueError(f'Gate closed: the last review of this code by {" and ".join(names)} did not pass')
    found, missing = evidence.problems(ROOT, n, required(n))
    if found:
        raise ValueError('Gate closed: ' + '; '.join(found))
    missing = sorted(set(missing) | set(s['cross_reviews_owed'].values()))
    return f'APPROVE M{n}' + (f' WITHOUT {" AND ".join(missing).upper()} REVIEW' if missing else '')


def rejected(n, provider, revision='HEAD'):
    """Exists while this provider's last review of this code was a FAIL, whatever the evidence file says."""
    return state_dir() / f'rejected-m{n}-{provider}-{evidence.digest(ROOT, revision)[:20]}'


def outcome(code, output, **details):
    """One evidence row. Skipped tests are named, so a pass never hides them."""
    output = worker.redact(output)
    return dict(result='fail' if code else 'pass', exit=code, skipped=skips(output),
                output=processes.end(output.strip(), 1500), **details)


def skips(output):
    """Names of skipped tests. With a docstring, unittest writes the name on one line and the description and skip on the next."""
    found, before = [], ''
    for line in output.splitlines():
        if (match := re.match(r'(.*?) \.\.\. skipped', line)):
            name = match[1]
            found.append(before if re.fullmatch(r'\S+ \(\S+\)', before) and not re.fullmatch(r'\S+ \(\S+\)', name) else name)
        before = line
    return found


def product_skips(output):
    """Skipped product tests as `pytest -rs` lists them: file, line and reason, each kept short. Nothing else of the output is kept."""
    found = re.findall(r'^SKIPPED \[\d+\] ([\w./-]{1,200}\.py:\d{1,6}): (.{1,200})$', output, re.M)
    return [f'{place}: {reason.strip()}' for place, reason in found][:50]


def unproven(n, revision='HEAD'):
    """Exists while the last verification of this code has not passed. One marker per version of the code."""
    return state_dir() / f'unproven-m{n}-{evidence.digest(ROOT, revision)[:20]}'


def verify(db, state, n):
    """Run the milestone checks now and write evidence for the owner to commit."""
    if git('status', '--porcelain'):
        raise ValueError('Commit all work before collecting evidence')
    head = git('rev-parse', 'HEAD')
    registry = processes.Registry(state / 'child.json')
    pending = unproven(n, head)
    pending.touch()
    # Every check fails until it reports. A timeout, crash or kill cannot leave an earlier pass behind.
    evidence.store(ROOT, n, head, checks={name: dict(result='fail', reason='did not finish', revision=head)
                                          for name in required(n)})
    data = collect(db, n, state, head, registry)
    print(json.dumps(data, indent=2))
    if any(row['result'] == 'fail' for row in data['checks'].values()):
        raise ValueError('Checks did not pass')
    pending.unlink()


@contextlib.contextmanager
def checkout(n, state, head):
    """A fresh copy of the commit for one check. Neither edits here nor an earlier check can change what runs."""
    tree = state / 'workers' / f'release-{n}' / ('review-' + os.urandom(5).hex())
    tree.parent.mkdir(parents=True, exist_ok=True)
    git('worktree', 'add', '--detach', str(tree), head)
    try:
        yield tree
    finally:
        processes.run(['git', 'worktree', 'remove', '--force', str(tree)], ROOT)


def collect(db, n, state, head, registry):
    def check(command):
        begin = time.time()
        with checkout(n, state, head) as tree:
            code, out, err = processes.run(command, tree, timeout=5400, env={**os.environ, 'LAB_TEST_NETWORK': '1', 'LAB_TEST_LAUNCHD': '0'}, registry=registry)
        print(processes.end(worker.redact(out + err), 6000))
        return outcome(code, out + err, command=' '.join(command), seconds=round(time.time() - begin), revision=head)
    evidence.store(ROOT, n, head, checks=dict(tests=check(['./lab', 'test'])))
    if n == 0:
        report = state / 'live-results.json'
        report.unlink(missing_ok=True)
        away = [p for p in PROVIDERS if p not in available(db)]  # a recorded limit is respected here too
        # The fixtures of this check go into a recorded folder, so a hard kill leaves none behind.
        with sandbox.disposable('lab-live-', registry) as box, checkout(n, state, head) as tree:
            code, out, err = processes.run([sys.executable, 'automation/live_smoke.py', str(report), *away], tree, timeout=5400, registry=registry,
                                           env=processes.environment(dict(TMPDIR=str(box / 'tmp'))))
        print(worker.redact(out + err))
        names = [name for name in CHECKS[0] if name.startswith('live_')]
        found = json.loads(report.read_text()) if report.exists() else {}
        waits = {row['provider']: row.pop('retry_after', None) for row in found.values() if row.get('provider')}
        with db:
            # A provider that answered a live check ends its series of limits first, so a limit met later in the
            # same run starts a new series instead of being added to the old one or erased with it.
            if not code:
                answered(db, *{name.split('_')[1] for name, row in found.items() if row.get('result') == 'pass' or row.get('answered') is True})
            for provider in waits.keys() - set(away):
                provider_limited(db, Quota(provider, waits[provider]))
        # A crashed or incomplete run fails every check it did not report.
        # Output is not kept. Provider diagnostics can quote prompts and do not belong in Git.
        missing = dict(result='fail')
        live = {k: {**outcome(code, '', command='automation/live_smoke.py', revision=head), **(missing if code else found.get(k, missing))} for k in names}
        return evidence.store(ROOT, 0, head, checks=live)
    else:
        # This script and its tests are agent-writable, so they get the same confinement as a candidate.
        # They need the public API and the engine, so the internet is available to them.
        begin, command = time.time(), ['sh', 'scripts/verify-milestone', str(n)]
        code, output = sandbox.verify(ROOT, head, command, ['python', 'npm'], state / 'cache', [ROOT, state], registry=registry, network=True, timeout=5400)
        print(processes.end(worker.redact(output), 6000))
        # Agents write this script and what it prints. Only its counts go into a file that is meant for Git.
        counts = ', '.join(re.findall(r'\b\d{1,6} (?:live checks passed|passed|failed|skipped)\b', output))
        row = outcome(code, counts, command=' '.join(command), seconds=round(time.time() - begin), revision=head)
        row['skipped'] = product_skips(worker.redact(output))  # which integrations were missing, never a silent pass
        return evidence.store(ROOT, n, head, checks=dict(milestone=row))


def release_review(db, state, n, provider):
    """One provider reviews the whole milestone in a read-only checkout."""
    if git('status', '--porcelain'):
        raise ValueError('Commit all work before requesting a review')
    if provider not in PROVIDERS:
        raise ValueError('Name the reviewer: codex or claude')
    if provider not in available(db):
        raise ValueError(f'{provider} is at its limit. ./lab status shows when it returns')
    scope = ('the development coordinator in automation/, tests/automation/, automation/launch_agent.py and lab'
             if n == 0 else f'milestone {n} of CHESS_POSITION_LAB_MASTER_SPEC.md')
    head = git('rev-parse', 'HEAD')  # read once. Everything below is about this commit, even if the branch moves
    data = evidence.load(ROOT, n, head)
    checks = data.get('checks', {}) if data.get('digest') == evidence.digest(ROOT, head) else {}
    found = ['the last verification did not pass'] if unproven(n, head).exists() else evidence.failing(ROOT, dict(checks=checks), required(n), head)
    if found:
        raise ValueError(f'The reviewer needs passing checks of this code ({found[0]}). Run ./lab verify {n} and commit the evidence first')
    directory = state / 'workers' / f'release-{n}'
    directory.mkdir(parents=True, exist_ok=True)
    marker = rejected(n, provider, head)
    try:
        answer = worker.review(ROOT, directory, head, head, f'This is a release review of {scope}. Read that code directly. '
                               'The diff is empty by design. Previous findings are in docs/agent/reviews. Findings recorded there as refuted or '
                               'accepted were decided with evidence: raise one again only if that reasoning is wrong, and say why. '
                               f'The coordinator verified this commit on this machine with these results:\n{json.dumps(checks, indent=1)}\n', provider, processes.Registry(state / 'child.json'))
    except Quota as error:
        with db:
            provider_limited(db, error)
        raise ValueError(str(error)) from error
    if answer['verdict'] != 'PASS':
        marker.touch()
    evidence.store(ROOT, n, head, reviews={provider: dict(answer, revision=head, checks=evidence.seen(data))})
    with db:
        answered(db, provider)  # an answer ends a series of limits, as it does for tasks
    if answer['verdict'] == 'PASS':
        marker.unlink(missing_ok=True)  # only now: a verdict that was not stored cannot replace an earlier rejection
    print(json.dumps(answer, indent=2))


def main():
    parser = argparse.ArgumentParser(prog='lab')
    parser.add_argument('action', choices='setup start status pause resume approve reject stop logs service verify review discard'.split(),
                        default='status', nargs='?')
    parser.add_argument('target', nargs='?')
    parser.add_argument('--by', help='reviewing provider for `review`')
    parser.add_argument('--branch', help='integration branch for `setup`')
    args = parser.parse_args()
    state = state_dir()
    os.umask(0o077)
    if args.action != 'setup' and not (state / 'queue.sqlite').exists():
        raise ValueError('Run ./lab setup on the integration branch first')
    if args.action == 'setup':  # before anything is created, so a wrong branch leaves nothing behind
        git('rev-parse', '--verify', 'refs/heads/' + (args.branch or git('symbolic-ref', '--short', 'HEAD')))
    state.mkdir(exist_ok=True)
    db = database(state)
    action = args.action
    if action == 'logs':
        for row in db.execute('SELECT ts,message FROM events ORDER BY rowid'):
            print(*row)
        return
    if action == 'status':
        print(json.dumps(status(db), indent=2))
        return
    if action in ('pause', 'stop'):
        with db:
            db.execute("UPDATE scheduler SET mode=? WHERE mode IN ('ready','paused','stopped','quota')", ('paused' if action == 'pause' else 'stopped',))
            record(db, action + ' requested. The current stage finishes first')
        return
    with (state / 'runner.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if action == 'service':
                with db:  # the service works, the owner's own run is just ahead of it
                    db.execute('UPDATE scheduler SET ticked=?,service=?', (time.time(), os.environ.get('LAB_SERVICE_RUN', '')))
                return
            raise ValueError('The coordinator is already running. Use ./lab stop, then retry') from None
        run_locked(db, state, action, args)


def milestone(value):
    if value is None or not re.fullmatch(r'[0-5]', value):
        raise ValueError('Specify a milestone number from 0 to 5')
    return int(value)


def run_locked(db, state, action, args):
    if processes.Registry(state / 'child.json').reap():
        with db:
            record(db, 'Stopped a process left by an interrupted run')
    gone, stuck = sandbox.sweep(state)
    if gone:
        with db:
            record(db, 'Removed the sandbox folder of an interrupted run')
    for box in stuck:
        print(f'{box} of an interrupted run cannot be removed. Delete it by hand', file=sys.stderr)
    # The lock is held and leftovers are stopped, so nothing uses these checkouts. Their branches remain.
    for tree in [*(state / 'workers').glob('*/implement-*'), *(state / 'workers').glob('*/review-*')]:
        processes.run(['git', 'worktree', 'remove', '--force', '--force', str(tree)], ROOT)
        shutil.rmtree(tree, ignore_errors=True)
    if action == 'setup':
        branch = args.branch or git('symbolic-ref', '--short', 'HEAD')
        with db:
            created = db.execute("INSERT OR IGNORE INTO scheduler(id,milestone,mode,wake,branch) VALUES(1,0,'ready',0,?)", (branch,)).rowcount
            current = db.execute('SELECT branch FROM scheduler').fetchone()[0]
            if not created and args.branch and branch != current:
                if db.execute("SELECT 1 FROM jobs WHERE phase!='done'").fetchone():
                    raise ValueError('Finish or discard the open task before changing the branch')
                db.execute('UPDATE scheduler SET branch=?', (branch,))
                record(db, f'Integration branch changed from {current} to {branch}')
        print(json.dumps(status(db), indent=2))
        return
    s = status(db)
    if action in ('approve', 'reject'):
        n = milestone(args.target)
        if n != s['milestone']:
            raise ValueError(f"The current milestone is M{s['milestone']}")
        head = git('rev-parse', 'HEAD')
        phrase = gate(db, n) if action == 'approve' else f'REJECT M{n}'
        confirm(phrase)
        # The gate is asked again: the branch, its files or a verdict can change while the question is open.
        if action == 'approve' and (gate(db, n) != phrase or git('rev-parse', 'HEAD') != head):
            raise ValueError('The branch changed while waiting for confirmation. Check it and approve again')
        with db:
            if action == 'approve':
                db.execute('INSERT OR REPLACE INTO approvals(milestone,revision) VALUES(?,?)', (n, head))
                db.execute("UPDATE scheduler SET milestone=?,mode='ready',problem=''", (n + 1,))
            elif s['mode'] != 'blocked':
                db.execute("UPDATE scheduler SET mode='paused'")
            record(db, f'Owner {action} M{n} at {head}')
        return
    if action == 'verify':
        return verify(db, state, milestone(args.target))
    if action == 'review':
        return release_review(db, state, milestone(args.target), args.by)
    if action == 'discard':
        row = db.execute("SELECT * FROM jobs WHERE id=? AND phase!='done'", (args.target,)).fetchone()
        if row is None:
            raise ValueError('Name an unfinished task')
        confirm('DISCARD ' + args.target)
        with db:
            pointer = state / 'workers' / args.target / 'checkpoint.json'
            late = json.loads(pointer.read_text()).get('late') if pointer.exists() else ''
            if late:  # about integrated code, not about the candidate being dropped
                worker.save(pointer, dict(late=late))
            else:
                pointer.unlink(missing_ok=True)
            db.execute('DELETE FROM jobs WHERE id=? AND rejected IS NULL', (args.target,))
            # What a late review rejected stays rejected, so this task cannot count as done again by itself.
            db.execute("UPDATE jobs SET phase='working',attempt=1,errors=0,base=?,candidate=NULL WHERE id=?", (git('rev-parse', 'HEAD'), args.target))
            db.execute('DELETE FROM owed WHERE task=?', (args.target,))
            record(db, f'Owner discarded the {args.target} candidate. Its work/ branches remain')
        return
    if action == 'resume' and s['mode'] == 'blocked':
        failed = db.execute("SELECT id FROM jobs WHERE phase!='done'").fetchone()
        confirm('RETRY ' + (failed['id'] if failed else 'REVIEW'))
        with db:
            db.execute("UPDATE jobs SET attempt=1,errors=0,reopened=0 WHERE phase!='done'")
            db.execute('UPDATE owed SET errors=0')
            db.execute("UPDATE scheduler SET mode='ready',problem='',starts=0")
            record(db, 'Owner authorized a fresh repair budget')
    elif action in ('resume', 'start'):
        with db:
            db.execute("UPDATE scheduler SET mode='ready' WHERE mode IN ('paused','stopped')")
    with db:
        db.execute('UPDATE scheduler SET ticked=?', (time.time(),))
        if action == 'service':
            db.execute('UPDATE scheduler SET service=?', (os.environ.get('LAB_SERVICE_RUN', ''),))
    try:
        while tick(db, state):
            pass
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        # Keep the reason where `status` and `logs` show it. Service output is easy to miss.
        with db:
            if db.execute('SELECT problem FROM scheduler').fetchone()[0] != brief(error):
                record(db, 'Cannot run: ' + brief(error))
            db.execute('UPDATE scheduler SET problem=?', (brief(error),))
        raise
    with db:
        db.execute("UPDATE scheduler SET problem='' WHERE mode!='blocked'")
    print(json.dumps(status(db), indent=2))


def terminate(signum, _frame):
    raise SystemExit(128 + signum)


if __name__ == '__main__':
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, terminate)
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, sqlite3.Error) as error:
        sys.exit(str(error))
