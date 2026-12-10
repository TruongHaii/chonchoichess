"""Gate evidence bound to the exact committed files it was produced from."""
import hashlib
import json
from pathlib import Path
import subprocess

from worker import PROTECTED, within

FOLDER = 'docs/agent/evidence'
# What M0 was verified and reviewed against, besides the coordinator itself.
BASIS = ('CHESS_POSITION_LAB_MASTER_SPEC.md', 'docs/adr', 'docs/agent/M0-REQUIREMENTS.md')
RECORDS = ('docs/agent/evidence', 'docs/agent/reviews', 'docs/agent/completed.json', 'docs/agent/STATUS.md', 'docs/agent/HANDOFF.md')


def digest(root, milestone, revision='HEAD'):
    """M0 covers the coordinator and its requirements. Later milestones cover every file except agent records."""
    tree = subprocess.check_output(['git', 'ls-tree', '-r', '-z', '--full-tree', revision], cwd=root)
    keep = []
    for entry in filter(None, tree.split(b'\0')):
        name = entry.split(b'\t', 1)[1].decode()
        if not within(name, RECORDS) and (milestone or within(name, PROTECTED + BASIS)):
            keep.append(entry)
    return hashlib.sha256(b'\0'.join(keep)).hexdigest()


def load(root, milestone):
    result = subprocess.run(['git', 'show', f'HEAD:{FOLDER}/m{milestone}.json'], cwd=root, capture_output=True, text=True)
    return json.loads(result.stdout) if not result.returncode else {}


def store(root, milestone, revision, **changes):
    """Bind results to the revision they were produced from. Results for older content are dropped."""
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    if head != revision:
        raise ValueError(f'The branch moved from {revision[:12]} to {head[:12]} during the run. Results were not stored')
    path, current = Path(root) / FOLDER / f'm{milestone}.json', digest(root, milestone, revision)
    data = json.loads(path.read_text()) if path.exists() else {}
    if data.get('digest') != current:
        data = dict(digest=current, checks={}, reviews={})
    for key, value in changes.items():
        data[key].update(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n')
    return data


def problems(root, milestone, required):
    """(blocking problems, providers whose review is missing)."""
    data = load(root, milestone)
    if not data:
        return [f'no committed evidence for M{milestone}. Run: ./lab verify {milestone}'], []
    if data.get('digest') != digest(root, milestone):
        return [f'M{milestone} evidence is for different code. Run: ./lab verify {milestone}'], []
    found = [f'check {name} is {data["checks"].get(name, {}).get("result", "missing")}' for name in required
             if data['checks'].get(name, {}).get('result') not in ('pass', 'unavailable')]
    reviews = data.get('reviews', {})
    found += [f'{name} review: {row["verdict"]}' for name, row in reviews.items() if row['verdict'] != 'PASS']
    missing = [name for name in ('codex', 'claude') if name not in reviews]
    if len(missing) == 2:
        found.append('no independent review of this code')
    # An unavailable provider never counts as a pass. The owner has to accept the gap by name.
    missing += [row['provider'] for name, row in data['checks'].items() if name in required and row.get('result') == 'unavailable']
    return found, missing
