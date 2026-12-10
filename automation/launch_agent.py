#!/usr/bin/env python3
"""Install or remove the per-user scheduler tick on macOS."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import time

import processes  # noqa: F401  (drops Git variables that point elsewhere)

LABEL = os.environ.get('LAB_SERVICE_LABEL', 'local.chess-position-lab.scheduler')
ROOT = Path(__file__).resolve().parents[1]
# macOS privacy controls deny launchd jobs access to these folders.
BLOCKED = ('Documents', 'Desktop', 'Downloads', 'Library/Mobile Documents', 'Library/CloudStorage')


def state():
    common = subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip()
    return (ROOT / common).resolve() / 'chess-lab'


def blocked(*paths):
    home = Path.home().resolve()
    return [str(p) for p in paths for name in BLOCKED if Path(p).resolve().is_relative_to(home / name)]


def configuration():
    paths = [str(Path(sys.executable).parent)]
    for executable in ('codex', 'claude', 'node', 'git'):
        location = shutil.which(executable)
        if location:
            paths.append(str(Path(location).parent))
    paths.extend(('/opt/homebrew/bin', '/usr/local/bin', '/usr/bin', '/bin'))
    log = str(state() / 'service.log')
    return {
        'Label': LABEL,
        'ProgramArguments': [str(ROOT / 'lab'), 'service'],
        'WorkingDirectory': str(ROOT),
        'EnvironmentVariables': {'PATH': ':'.join(dict.fromkeys(paths))},
        'RunAtLoad': True,
        'StartInterval': 60,
        'ProcessType': 'Background',
        'Umask': 0o077,
        'StandardOutPath': '/dev/null',
        'StandardErrorPath': log,
    }


def ticked():
    result = subprocess.run([str(ROOT / 'lab'), 'status'], capture_output=True, text=True)
    return json.loads(result.stdout)['ticked'] if not result.returncode else 0


def uninstall(path, domain):
    subprocess.run(['launchctl', 'bootout', f'{domain}/{LABEL}'], capture_output=True)
    end = time.time() + 15  # bootout returns before the job is gone
    while time.time() < end and not subprocess.run(['launchctl', 'print', f'{domain}/{LABEL}'], capture_output=True).returncode:
        time.sleep(.2)
    if not subprocess.run(['launchctl', 'print', f'{domain}/{LABEL}'], capture_output=True).returncode:
        # Keep the file: it is how the owner finds and removes a job that is still loaded.
        sys.exit(f'{LABEL} is still running. Try again, or run: launchctl bootout {domain}/{LABEL}')
    path.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=('install', 'uninstall', 'print'))
    operation = parser.parse_args().operation
    if operation == 'print':
        sys.stdout.buffer.write(plistlib.dumps(configuration()))
        return
    if sys.platform != 'darwin':
        parser.error('Installation requires macOS and a logged-in GUI user.')
    path = Path.home() / 'Library/LaunchAgents' / (LABEL + '.plist')
    domain = f'gui/{os.getuid()}'
    if operation == 'uninstall':
        uninstall(path, domain)
        print('Removed', LABEL)
        return
    if found := blocked(ROOT, state()):
        sys.exit(f'macOS does not let background services read {found[0]}. Clone the repository outside Documents, '
                 'Desktop, Downloads and iCloud (for example ~/Developer), run ./lab setup there, then install again. '
                 'Do not grant Full Disk Access to a shell.')
    ready = subprocess.run([str(ROOT / 'lab'), 'status'], capture_output=True, text=True)
    if ready.returncode:
        sys.exit(ready.stderr.strip() or 'Run ./lab setup first')
    if path.exists():
        sys.exit('Already installed. Run uninstall first')
    if not subprocess.run(['launchctl', 'print', f'{domain}/{LABEL}'], capture_output=True).returncode:
        # Checked before anything is written: the cleanup below must only ever remove what this run started.
        sys.exit(f'{LABEL} is already loaded from another file. Remove it first: launchctl bootout {domain}/{LABEL}')
    before = ticked()
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(plistlib.dumps(configuration()))
    result = subprocess.run(['launchctl', 'bootstrap', domain, str(path)], capture_output=True, text=True)
    end = time.time() + 20
    while not result.returncode and time.time() < end:
        if ticked() > before:
            print('Installed', LABEL, 'and confirmed one service tick')
            return
        time.sleep(.5)
    uninstall(path, domain)
    sys.exit('The service did not run, so it was removed. ' + (result.stderr.strip() or f'See {state() / "service.log"}'))


if __name__ == '__main__':
    main()
