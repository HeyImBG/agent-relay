"""One private snapshot per task. Never lock the file we atomically replace."""
import fcntl
import json
import os
import re
from contextlib import contextmanager
from pathlib import Path


def directory():
    root = Path(os.environ.get("RELAY_HOME", "~/.local/state/agent-relay")).expanduser()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root.resolve()


@contextmanager
def locked(task_id):
    if not re.fullmatch("[0-9a-f]{12}", task_id):
        raise ValueError("invalid task ID")
    with (directory() / (task_id + ".lock")).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("task is already running") from None
        yield


def save(task):
    path = directory() / (task["id"] + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(task, indent=2) + "\n")
    tmp.replace(path)


def load(task_id):
    return json.loads((directory() / (task_id + ".json")).read_text())


def history():
    for path in directory().glob("*.json"):
        task = json.loads(path.read_text())
        if task["status"] in ("passed", "failed") and task.get("review") != "invalid":
            yield task
