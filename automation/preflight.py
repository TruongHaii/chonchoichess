"""Inspect local CLI capabilities without storing provider responses."""
import json
from pathlib import Path
import platform
import shutil
import subprocess

from processes import environment
from providers import CODEX_READS


def output(*command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=20, env=environment())
    return result.returncode, result.stdout + result.stderr


def check():
    if platform.system() != 'Darwin':
        print('Note: agent-written code is sandboxed on macOS only. Task verification is disabled here.')
    for name, args, flags in (
        ("git", ["worktree", "-h"], ["add"]),
        ("codex", ["exec", "--help"], ["--ephemeral", "--ignore-user-config", "--config", "--output-schema", "--json"]),
        ("claude", ["--help"], ["--restricted", "--strict-mcp-config", "--permission-mode", "--json-schema", "--tools"]),
    ):
        if not shutil.which(name):
            raise ValueError(f"Missing command: {name}")
        _, help_text = output(name, *args)
        if any(flag not in help_text for flag in flags):
            raise ValueError(f"{name} CLI interface is incompatible")
        print(output(name, "--version")[1].splitlines()[-1])
    if platform.system() == 'Darwin':
        probe = ("codex", "sandbox", *CODEX_READS, "--", "/bin/ls")
        if output(*probe, str(Path.home()))[0] == 0 or output(*probe, "/usr/bin")[0] != 0:
            raise ValueError("Codex does not enforce the checkout-only read profile")
    code, status = output("codex", "login", "status")
    if code or "Logged in using ChatGPT" not in status:
        raise ValueError("Codex requires ChatGPT login")
    code, status = output("claude", "auth", "status")
    account = json.loads(status) if not code else {}
    if not account.get("loggedIn") or account.get("authMethod") != "claude.ai" or account.get("apiProvider") != "firstParty":
        raise ValueError("Claude requires first-party subscription login")


if __name__ == '__main__':
    try:
        check()
    except ValueError as error:
        raise SystemExit(str(error))
