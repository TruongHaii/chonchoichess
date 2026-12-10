"""Inspect local CLI capabilities without storing provider responses."""
import json
import platform
import shutil
import subprocess


def output(*command):
    result = subprocess.run(command, capture_output=True, text=True, timeout=20)
    return result.returncode, result.stdout + result.stderr


def check():
    if platform.system() != 'Darwin':
        print('Note: agent-written code is sandboxed on macOS only. Task verification is disabled here.')
    for name, args, flags in (
        ("git", ["worktree", "-h"], ["add"]),
        ("codex", ["exec", "--help"], ["--ephemeral", "--ignore-user-config", "--sandbox", "--output-schema", "--json"]),
        ("claude", ["--help"], ["--restricted", "--strict-mcp-config", "--permission-mode", "--json-schema", "--tools"]),
    ):
        if not shutil.which(name):
            raise ValueError(f"Missing command: {name}")
        _, help_text = output(name, *args)
        if any(flag not in help_text for flag in flags):
            raise ValueError(f"{name} CLI interface is incompatible")
        print(output(name, "--version")[1].splitlines()[-1])
    code, status = output("codex", "login", "status")
    if code or "Logged in using ChatGPT" not in status:
        raise ValueError("Codex requires ChatGPT login")
    code, status = output("claude", "auth", "status")
    account = json.loads(status) if not code else {}
    if account.get("authMethod") != "claude.ai" or account.get("apiProvider") != "firstParty":
        raise ValueError("Claude requires first-party subscription login")


if __name__ == '__main__':
    try:
        check()
    except ValueError as error:
        raise SystemExit(str(error))
