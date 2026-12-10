#!/usr/bin/env python3
"""Install or remove the per-user scheduler tick on macOS."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys

LABEL = "local.chess-position-lab.scheduler"
ROOT = Path(__file__).resolve().parents[1]


def configuration():
    paths = [str(Path(sys.executable).parent)]
    for executable in ("codex", "claude", "node", "git"):
        location = shutil.which(executable)
        if location:
            paths.append(str(Path(location).parent))
    paths.extend(("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"))
    return {
        "Label": LABEL,
        "ProgramArguments": [str(ROOT / "lab"), "service"],
        "WorkingDirectory": str(ROOT),
        "EnvironmentVariables": {"PATH": ":".join(dict.fromkeys(paths))},
        "RunAtLoad": True,
        "StartInterval": 60,
        "ProcessType": "Background",
        "Umask": 0o077,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("install", "uninstall", "print"))
    operation = parser.parse_args().operation
    config = configuration()
    if operation == "print":
        sys.stdout.buffer.write(plistlib.dumps(config))
        return
    if sys.platform != "darwin":
        parser.error("Installation requires macOS and a logged-in GUI user.")
    path = Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")
    domain = f"gui/{os.getuid()}"
    if operation == "install":
        path.parent.mkdir(exist_ok=True, parents=True)
        with path.open("xb") as stream:
            plistlib.dump(config, stream)
        try:
            subprocess.run(["launchctl", "bootstrap", domain, str(path)], check=True)
        except subprocess.CalledProcessError:
            path.unlink()
            raise
    elif path.exists():
        loaded = subprocess.run(["launchctl", "print", f"{domain}/{LABEL}"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if loaded.returncode == 0:
            subprocess.run(["launchctl", "bootout", domain, str(path)], check=True)
        path.unlink()


if __name__ == "__main__":
    main()
