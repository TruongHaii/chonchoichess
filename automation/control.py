"""Serial, crash-recoverable milestone coordinator. All paths are local."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from worker import execute, Quota

ROOT = Path(__file__).resolve().parents[1]
MAX_ATTEMPTS = 3
MAX_QUOTA_DEFERRALS = 6


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def tasks():
    return json.loads((ROOT / "docs/agent/tasks.json").read_text())


def database(state):
    db = sqlite3.connect(state / "queue.sqlite", timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS scheduler(id INTEGER PRIMARY KEY CHECK(id=1),
        milestone INTEGER, mode TEXT, wake REAL, branch TEXT);
    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, base TEXT, attempt INTEGER,
        phase TEXT, candidate TEXT);
    CREATE TABLE IF NOT EXISTS events(ts TEXT DEFAULT CURRENT_TIMESTAMP, message TEXT);
    """)
    columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
    if "deferrals" not in columns:
        db.execute("ALTER TABLE jobs ADD COLUMN deferrals INTEGER NOT NULL DEFAULT 0")
    return db


def record(db, msg):
    db.execute("INSERT INTO events(message) VALUES (?)", (msg,))


def status(db):
    result = dict(db.execute("SELECT * FROM scheduler").fetchone())
    rows = db.execute("SELECT * FROM jobs ORDER BY rowid").fetchall()
    result.update(completed={r["id"]: r["candidate"] for r in rows if r["phase"] == "done"},
                  jobs=[dict(r) for r in rows])
    return result


def require_integrated(completed):
    for task_id, revision in completed.items():
        result = subprocess.run(["git", "merge-base", "--is-ancestor", revision, "HEAD"], cwd=ROOT)
        if result.returncode:
            raise ValueError(f"Restore verified revision for {task_id} before proceeding")


def gate(db, n):
    if n == 0:
        path = "docs/agent/m0-verified.json"
        evidence = json.loads(git("show", "HEAD:" + path))
        return all(evidence.get(k) == "pass" for k in
                   ("simulation", "codex", "claude", "recovery", "gate"))
    group = [t for t in tasks() if t["milestone"] == n]
    completed = status(db)["completed"]
    require_integrated(completed)
    return (group and all(t["id"] in completed for t in group)
            and completed[group[-1]["id"]] == git("rev-parse", "HEAD"))


def tick(db, state):
    s = status(db)
    if s["mode"] == "quota" and time.time() >= s["wake"]:
        with db:
            db.execute("UPDATE scheduler SET mode='ready',wake=0 WHERE mode='quota'")
        return True
    if s["mode"] != "ready" or not 1 <= s["milestone"] <= 4:
        return False
    if git("symbolic-ref", "--short", "HEAD") != s["branch"] or git("status", "--porcelain"):
        raise ValueError("Restore the clean integration branch before running")
    require_integrated(s["completed"])
    group = [t for t in tasks() if t["milestone"] == s["milestone"] and t["id"] not in s["completed"]]
    if not group:
        return False
    task = next((t for t in group if set(t["dependencies"]) <= s["completed"].keys()), None)
    if task is None:
        raise ValueError("Dependency graph has no eligible task")
    key = task["id"]
    with db:
        db.execute("INSERT OR IGNORE INTO jobs(id,base,attempt,phase,candidate) VALUES(?,?,1,'working',NULL)", (key, git("rev-parse", "HEAD")))
    job = db.execute("SELECT * FROM jobs WHERE id=?", (key,)).fetchone()
    if job["phase"] == "working":
        if git("rev-parse", "HEAD") != job["base"]:
            with db:
                db.execute("UPDATE scheduler SET mode='blocked'")
                record(db, key + " integration base moved; owner retry required")
            return False
        try:
            sha = execute(ROOT, task, state, job["attempt"])
        except Quota as error:
            # Resume the same checkpoint after a conservative cooldown.
            count = job["deferrals"] + 1
            delay = max(3600, getattr(error, "retry_after", 0) or 0)
            mode = "blocked" if count >= MAX_QUOTA_DEFERRALS else "quota"
            with db:
                db.execute("UPDATE jobs SET deferrals=? WHERE id=?", (count, key))
                db.execute("UPDATE scheduler SET mode=CASE WHEN mode='ready' OR ?='blocked' THEN ? ELSE mode END,wake=?",
                           (mode, mode, time.time() + delay))
                record(db, f"{key} provider limit, deferral {count}/{MAX_QUOTA_DEFERRALS}")
            return False
        except RuntimeError as error:
            with db:
                record(db, f"{key} attempt {job['attempt']} failed: {str(error)[:240]}")
                if job["attempt"] >= MAX_ATTEMPTS:
                    db.execute("UPDATE scheduler SET mode='blocked'")
                else:
                    db.execute("UPDATE jobs SET attempt=attempt+1 WHERE id=?", (key,))
            return True
        with db:
            db.execute("UPDATE jobs SET phase='verified',deferrals=0,candidate=? WHERE id=?", (sha, key))
        return True
    sha = job["candidate"]
    head = git("rev-parse", "HEAD")
    if head != sha:
        if head != job["base"]:
            raise ValueError("Integration branch diverged")
        git("merge", "--ff-only", sha)
    with db:
        db.execute("UPDATE jobs SET phase='done' WHERE id=?", (key,))
        record(db, f"{key} verified and integrated {sha}")
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices="setup start status pause resume approve reject stop logs service".split(),
                        default="status", nargs="?")
    parser.add_argument("milestone", nargs="?", type=int)
    args = parser.parse_args()
    state = (ROOT / git("rev-parse", "--git-common-dir")).resolve() / "chess-lab"
    os.umask(0o077)
    state.mkdir(exist_ok=True)
    db = database(state)
    with db:
        db.execute("INSERT OR IGNORE INTO scheduler VALUES(1,0,'ready',0,?)", (git("symbolic-ref","--short","HEAD"),))
    action = args.action
    if action in ("status", "setup"):
        print(json.dumps(status(db), indent=2))
    elif action == "logs":
        for row in db.execute("SELECT ts,message FROM events ORDER BY rowid"):
            print(*row)
    elif action in ("pause", "stop"):
        with db:
            db.execute("UPDATE scheduler SET mode=? WHERE mode IN ('ready','paused','stopped','quota')",
                       ("paused" if action == "pause" else "stopped",))
            record(db, action + " requested at checkpoint")
    else:
        with (state / "runner.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            s = status(db)
            if action in ("approve", "reject"):
                n = args.milestone
                if n != s["milestone"] or n not in range(5):
                    raise ValueError("Specify the current milestone number")
                if not sys.stdin.isatty() or input(f"Type {action.upper()} M{n}: ") != f"{action.upper()} M{n}":
                    raise ValueError("Owner confirmation required")
                if action == "approve" and (git("symbolic-ref", "--short", "HEAD") != s["branch"] or git("status", "--porcelain")):
                    raise ValueError("Approval requires the clean integration branch")
                if action == "approve" and not gate(db, n):
                    raise ValueError("Missing verified milestone evidence")
                with db:
                    if action == "reject" and s["mode"] == "blocked":
                        record(db, f"Owner reject M{n} at {git('rev-parse','HEAD')}")
                        return
                    db.execute("UPDATE scheduler SET milestone=?,mode=?",
                               (n+1 if action=="approve" else n, "ready" if action=="approve" else "paused"))
                    record(db, f"Owner {action} M{n} at {git('rev-parse','HEAD')}")
                return
            if action == "resume" and s["mode"] == "blocked":
                if git("symbolic-ref", "--short", "HEAD") != s["branch"] or git("status", "--porcelain"):
                    raise ValueError("Retry requires the clean integration branch")
                require_integrated(s["completed"])
                failed = db.execute("SELECT id FROM jobs WHERE phase='working'").fetchone()
                if not failed or not sys.stdin.isatty():
                    raise ValueError("Inspect the failed checkpoint and resume from an owner terminal")
                phrase = "RETRY " + failed["id"]
                if input(f"After diagnosing the failure, type {phrase}: ") != phrase:
                    raise ValueError("Fresh repair budget requires owner confirmation")
                with db:
                    db.execute("UPDATE jobs SET attempt=1,deferrals=0,base=?,candidate=NULL WHERE id=?",
                               (git("rev-parse", "HEAD"), failed["id"]))
                    db.execute("UPDATE scheduler SET mode=CASE WHEN wake>? THEN 'quota' ELSE 'ready' END", (time.time(),))
                    record(db, "Owner authorized fresh repair budget for " + failed["id"])
            if action == "resume":
                with db:
                    db.execute("UPDATE scheduler SET mode=CASE WHEN wake>? THEN 'quota' ELSE 'ready' END WHERE mode IN ('paused','stopped')", (time.time(),))
            while tick(db, state):
                pass
            print(json.dumps(status(db), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, sqlite3.Error) as error:
        sys.exit(str(error))
