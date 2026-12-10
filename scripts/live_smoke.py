"""Exercise both subscription CLIs on a disposable, non-product repository."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "automation"))
from worker import execute, Quota


def main():
    with tempfile.TemporaryDirectory(prefix="chess-bootstrap-") as tmp:
        repo = Path(tmp).resolve() / "fixture"
        repo.mkdir()
        def git(*args):
            subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
        git("init")
        git("config", "user.name", "Bootstrap Fixture")
        git("config", "user.email", "fixture@example.invalid")
        (repo / "CHESS_POSITION_LAB_MASTER_SPEC.md").write_text(
            "Disposable integration fixture. Fulfill only the assigned plain-text task.\n")
        git("add", "CHESS_POSITION_LAB_MASTER_SPEC.md")
        git("commit", "-m", "fixture")
        task = dict(id="M0-smoke", owner="codex", scope=["fixture.txt"], dependencies=[],
                    acceptance="Create fixture.txt with exactly the text verified followed by a newline.",
                    verify=[sys.executable, "-c", "from pathlib import Path; assert Path('fixture.txt').read_bytes()==b'verified\\n'"])
        state = repo / ".git/chess-lab"
        for attempt in range(1, 4):
            try:
                sha = execute(repo, task, state, attempt)
                print("Real implementation, counterpart review and byte check passed at", sha)
                return
            except Quota:
                raise
            except RuntimeError:
                checkpoint = state / "workers/M0-smoke/checkpoint.json"
                phase = json.loads(checkpoint.read_text())["phase"] if checkpoint.exists() else "setup"
                print(f"Fixture attempt {attempt} failed at {phase}", flush=True)
                if attempt == 3:
                    raise


if __name__ == "__main__":
    main()
