"""One private snapshot per task. Never lock the file we atomically replace."""
import fcntl
import json
import os
import re
import sys
import time
from contextlib import contextmanager
from pathlib import Path


def directory():
    root = Path(os.environ.get("RELAY_HOME", "~/.local/state/agent-relay")).expanduser()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root.resolve()


def check_id(task_id):
    if not re.fullmatch("[0-9a-f]{12}", task_id):
        raise ValueError("invalid task ID")


@contextmanager
def locked(task_id):
    check_id(task_id)
    with (directory() / (task_id + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("task is already running") from None
        yield


def save(task):
    path = directory() / (task["id"] + ".json")
    task["updated"] = time.time()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(task, indent=2) + "\n")
    tmp.replace(path)


def validate(task, task_id):
    if task["id"] != task_id or task["status"] not in (
            "new", "running", "paused", "verified", "passed", "failed"):
        raise ValueError
    for key in ("text", "config", "cwd", "category", "verify"):
        if not isinstance(task[key], str):
            raise ValueError
    if not isinstance(task["attempts"], list) or not isinstance(task["steps"], list):
        raise ValueError
    for name, command in task["steps"]:
        if not isinstance(name, str) or not isinstance(command, str):
            raise ValueError
    for key in ("floor", "difficulty", "timeout", "check_timeout"):
        if type(task[key]) is not int or task[key] < (0 if key == "floor" else 1):
            raise ValueError
    if task["difficulty"] > 4:
        raise ValueError
    for row in task["attempts"]:
        if not all(isinstance(row[k], str) for k in ("name", "provider", "model",
                                                     "result", "output", "check")):
            raise ValueError
        if not isinstance(row["at"], (int, float)):
            raise ValueError
    if task.get("protect") and not isinstance(task.get("baseline"), dict):
        raise ValueError
    if "group" in task:
        group = task["group"]
        if type(group["pid"]) is not int or group["pid"] <= 0 or "identity" not in group:
            raise ValueError


def load(task_id):
    check_id(task_id)
    path = directory() / (task_id + ".json")
    try:
        task = json.loads(path.read_text())
        validate(task, task_id)
        if "updated" not in task:
            task["updated"] = path.stat().st_mtime
        for stamp in [task["updated"], *(row["at"] for row in task["attempts"])]:
            if not 0 <= stamp < 253402300800:
                raise ValueError
        progress = task.get("progress", {})
        if not isinstance(progress, dict) or any(
                type(row["passed"]) is not bool for row in progress.values()):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise ValueError(f"invalid task snapshot: {path.name}") from error
    return task


def snapshots():
    for path in directory().glob("*.json"):
        try:
            yield load(path.stem)
        except (ValueError, OSError) as error:
            print("relay: skipping", error, file=sys.stderr)


def history():
    for task in snapshots():
        if task["status"] in ("passed", "failed") and task.get("review") != "invalid":
            yield task
