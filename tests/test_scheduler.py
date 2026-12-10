"""Operator-level simulations. Each case has its own repo, journal and fake CLIs."""
import json
import os
from pathlib import Path
import plistlib
import pty
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1]
M0 = dict.fromkeys(("simulation", "codex", "claude", "recovery", "gate"), "pass")
WORKER = """
import os
import subprocess
from pathlib import Path

class Quota(RuntimeError):
    pass

def execute(root, task, state, attempt):
    record = Path(os.environ["LAB_TEST_RECORD"])
    with record.open("a") as output:
        print(task["id"], attempt, file=output)
    behavior = os.environ.get("LAB_TEST_BEHAVIOR")
    if behavior == "crash":
        os._exit(70)
    if behavior == "fail":
        raise RuntimeError("simulated verifier failure")
    if behavior == "quota":
        raise Quota("simulated rate limit")
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], cwd=root, text=True).strip()
    return subprocess.check_output(
        ["git", "commit-tree", tree, "-p", "HEAD", "-m", task["id"]], cwd=root, text=True
    ).strip()
"""


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "project"
        self.root.mkdir()
        self.records = Path(temp.name) / "calls"
        self.env = dict(os.environ, LAB_TEST_RECORD=str(self.records), PYTHONDONTWRITEBYTECODE="1")
        self.env.update({key: "Simulation" for key in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME")})
        self.env.update({key: "sim@example.invalid" for key in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL")})
        shutil.copytree(SOURCE / "automation", self.root / "automation",
                        ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / "automation/worker.py").write_text(WORKER)
        shutil.copy2(SOURCE / ".gitignore", self.root)
        shutil.copy2(SOURCE / "CHESS_POSITION_LAB_MASTER_SPEC.md", self.root)
        folder = self.root / "docs/agent"
        folder.mkdir(parents=True)
        tasks = [
            dict(id="M1-A", milestone=1, owner="codex", dependencies=[], scope=["apps/"],
                 acceptance="simulation", verify=["python3", "-V"]),
            dict(id="M2-B", milestone=2, owner="claude", dependencies=["M1-A"], scope=["apps/"],
                 acceptance="simulation", verify=["python3", "-V"]),
        ]
        (folder / "tasks.json").write_text(json.dumps(tasks))
        self.git("init", "-q", "-b", "bootstrap/m0")
        self.git("add", ".")
        self.git("commit", "-qm", "simulated bootstrap")
        self.command("setup")

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, env=self.env,
                              text=True, capture_output=True, check=True).stdout.strip()

    def command(self, *args, confirm=None, check=True):
        cmd = [sys.executable, "automation/control.py", *args]
        opts = dict(cwd=self.root, env=self.env, text=True, capture_output=True, timeout=15)
        if confirm is None:
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, **opts)
        else:
            master, slave = pty.openpty()
            try:
                os.write(master, (confirm + "\n").encode())
                result = subprocess.run(cmd, stdin=slave, **opts)
            finally:
                os.close(slave)
                os.close(master)
        if check:
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def status(self):
        return json.loads(self.command("status").stdout)

    def supply_evidence(self, commit=True):
        path = "docs/agent/m0-verified.json"
        (self.root / path).write_text(json.dumps(M0))
        if commit:
            self.git("add", path)
            self.git("commit", "-qm", "simulation evidence")

    def open_gate(self):
        self.supply_evidence()
        self.command("approve", "0", confirm="APPROVE M0")

    def calls(self):
        return self.records.read_text().splitlines() if self.records.exists() else []

    def test_closed_gate_survives_service_restart_and_resume(self):
        self.command("start")
        self.command("resume")
        self.command("service")
        self.assertEqual(self.status()["milestone"], 0)
        self.assertFalse(self.calls())

    def test_gate_requires_tracked_evidence_and_typed_owner_approval(self):
        self.supply_evidence(commit=False)
        self.command("approve", "0", confirm="APPROVE M0", check=False)
        self.assertEqual(self.status()["milestone"], 0)
        self.supply_evidence()
        self.command("approve", "0", check=False)
        self.command("approve", "0", confirm="WRONG", check=False)
        self.command("approve", "1", confirm="APPROVE M1", check=False)
        self.assertEqual(self.status()["milestone"], 0)
        self.command("approve", "0", confirm="APPROVE M0")
        self.assertEqual(self.status()["milestone"], 1)

    def test_verified_commit_integrates_once_then_waits_for_next_gate(self):
        self.open_gate()
        self.command("start")
        self.command("service")
        self.assertIn("M1-A", self.status()["completed"])
        self.assertEqual(self.git("log", "-1", "--format=%s"), "M1-A")
        self.assertEqual([line.split()[0] for line in self.calls()], ["M1-A"])

    def test_gate_checks_integrated_commit_is_still_reachable(self):
        self.open_gate()
        approved = self.git("rev-parse", "HEAD")
        self.command("start")
        self.git("reset", "--hard", approved)
        self.command("approve", "1", confirm="APPROVE M1", check=False)
        self.assertEqual(self.status()["milestone"], 1)

    def test_gate_requires_current_verified_tip(self):
        self.open_gate()
        self.command("start")
        self.git("commit", "--allow-empty", "-qm", "later change")
        self.command("approve", "1", confirm="APPROVE M1", check=False)
        self.assertEqual(self.status()["milestone"], 1)

    def test_retry_accepts_owner_repaired_base(self):
        self.open_gate()
        self.env["LAB_TEST_BEHAVIOR"] = "fail"
        self.command("start")
        self.git("commit", "--allow-empty", "-qm", "repair setup")
        del self.env["LAB_TEST_BEHAVIOR"]
        self.command("resume", confirm="RETRY M1-A")
        self.assertIn("M1-A", self.status()["completed"])

    def test_crash_resumes_from_persistent_task(self):
        self.open_gate()
        self.env["LAB_TEST_BEHAVIOR"] = "crash"
        self.assertNotEqual(self.command("start", check=False).returncode, 0)
        self.assertFalse(self.status()["completed"])
        del self.env["LAB_TEST_BEHAVIOR"]
        self.command("resume")
        self.assertIn("M1-A", self.status()["completed"])
        self.assertEqual(len(self.calls()), 2)

    def test_verification_failure_has_bounded_retries(self):
        self.open_gate()
        self.env["LAB_TEST_BEHAVIOR"] = "fail"
        self.command("start", check=False)
        for _ in range(5):
            self.command("service", check=False)
        self.assertTrue(1 <= len(self.calls()) <= 3, self.calls())
        self.assertEqual(self.status()["mode"], "blocked")
        self.assertFalse(self.status()["completed"])

    def test_quota_checkpoint_resists_early_service_tick(self):
        self.open_gate()
        self.env["LAB_TEST_BEHAVIOR"] = "quota"
        self.command("start", check=False)
        self.assertEqual(self.status()["mode"], "quota")
        self.command("service", check=False)
        self.assertEqual(len(self.calls()), 1)
        self.assertFalse(self.status()["completed"])

    def test_quota_resume_at_reset_reuses_attempt(self):
        self.open_gate()
        self.env["LAB_TEST_BEHAVIOR"] = "quota"
        self.command("start", check=False)
        store = self.root / ".git/chess-lab/queue.sqlite"
        with sqlite3.connect(store) as db:
            db.execute("UPDATE scheduler SET wake=0")
        db.close()
        del self.env["LAB_TEST_BEHAVIOR"]
        self.command("service")
        self.assertEqual(self.calls(), ["M1-A 1", "M1-A 1"])
        self.assertIn("M1-A", self.status()["completed"])

    def test_rejection_records_decision_and_keeps_gate_closed(self):
        self.supply_evidence()
        self.command("reject", "0", confirm="REJECT M0")
        self.command("service")
        self.assertFalse(self.calls())
        self.assertEqual(self.status()["milestone"], 0)
        self.assertIn("reject", self.command("logs").stdout.lower())

    def test_service_preserves_operator_pause_and_stop(self):
        self.open_gate()
        for command, mode in (("pause", "paused"), ("stop", "stopped")):
            self.command(command)
            self.command("service")
            self.assertEqual(self.status()["mode"], mode)
        self.assertFalse(self.calls())


class LaunchConfigurationTest(unittest.TestCase):
    def test_launch_agent_runs_only_service_tick(self):
        config = plistlib.loads(subprocess.check_output(
            [sys.executable, SOURCE / "scripts/launch_agent.py", "print"]
        ))
        self.assertEqual(config["ProgramArguments"], [str(SOURCE / "lab"), "service"])
        self.assertEqual(config["StartInterval"], 60)
        self.assertEqual(set(config["EnvironmentVariables"]), {"PATH"})


if __name__ == "__main__":
    unittest.main()
