"""Gate evidence bound to the exact committed files it was produced from."""
import hashlib
import json
from pathlib import Path
import subprocess

from worker import within

FOLDER = 'docs/agent/evidence'
RECORDS = ('docs/agent/evidence', 'docs/agent/reviews', 'docs/agent/completed.json', 'docs/agent/STATUS.md', 'docs/agent/HANDOFF.md')


def digest(root, revision='HEAD'):
    """Every committed file except agent records. Any of them can change what a check runs or a reviewer reads."""
    tree = subprocess.check_output(['git', 'ls-tree', '-r', '-z', '--full-tree', revision], cwd=root)
    keep = []
    for entry in filter(None, tree.split(b'\0')):
        name = entry.split(b'\t', 1)[1].decode()
        if not within(name, RECORDS):
            keep.append(entry)
    return hashlib.sha256(b'\0'.join(keep)).hexdigest()


def load(root, milestone, revision='HEAD'):
    result = subprocess.run(['git', 'show', f'{revision}:{FOLDER}/m{milestone}.json'], cwd=root, capture_output=True, text=True)
    return json.loads(result.stdout) if not result.returncode else {}


def store(root, milestone, revision, **changes):
    """Bind results to the revision they were produced from. Results for older content are dropped."""
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    if head != revision:
        raise ValueError(f'The branch moved from {revision[:12]} to {head[:12]} during the run. Results were not stored')
    path, current = Path(root) / FOLDER / f'm{milestone}.json', digest(root, revision)
    data = json.loads(path.read_text()) if path.exists() else {}
    if data.get('digest') != current:
        data = dict(digest=current, checks={}, reviews={})
    for key, value in changes.items():
        data[key].update(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')
    return data


def seen(data):
    """Identity of the check results. A review counts only for the results its reviewer was shown."""
    return hashlib.sha256(json.dumps(data.get('checks', {}), sort_keys=True).encode()).hexdigest()


def same_code(root, revision, code='HEAD'):
    try:
        return bool(revision) and digest(root, revision) == digest(root, code)
    except subprocess.CalledProcessError:
        return False


def failing(root, data, required, code='HEAD'):
    """Why the recorded checks do not prove this code. Empty when they do."""
    found = []
    for name in required:
        row = data.get('checks', {}).get(name, {})
        # Only a provider check can be unavailable. Everything else has to pass with exit status 0.
        if row.get('result') not in (('pass', 'unavailable') if name.startswith('live_') else ('pass',)):
            found.append(f'check {name} is {row.get("result", "missing")}')
        elif row.get('exit') != 0:
            found.append(f'check {name} has exit status {row.get("exit")}')
        elif not same_code(root, row.get('revision'), code):
            found.append(f'check {name} ran on different code')
    return found


def problems(root, milestone, required):
    """(blocking problems, providers whose review is missing)."""
    data = load(root, milestone)
    if not data:
        return [f'no committed evidence for M{milestone}. Run: ./lab verify {milestone}'], []
    if data.get('digest') != digest(root):
        return [f'M{milestone} evidence is for different code. Run: ./lab verify {milestone}'], []
    found = failing(root, data, required)
    reviews = data.get('reviews', {})
    found += [f'{name} review: {row["verdict"]}' for name, row in reviews.items() if row['verdict'] != 'PASS']
    # A verdict on other code or on earlier check results is no review of this state. A FAIL still blocks above.
    current = [name for name, row in reviews.items() if same_code(root, row.get('revision')) and row.get('checks') == seen(data)]
    missing = [name for name in ('codex', 'claude') if name not in current]
    if len(missing) == 2:
        found.append('no independent review of this code and its current checks')
    # An unavailable provider never counts as a pass. The owner has to accept the gap by name.
    missing += [row['provider'] for name, row in data['checks'].items() if name in required and row.get('result') == 'unavailable']
    return found, missing
