"""Leave successful changes on a review branch. Keep unfinished trees for resume."""
from pathlib import Path
import subprocess

from . import protect, state


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True, timeout=120,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.strip()


def prepare(task, isolated):
    try:
        task["base"] = git(task["cwd"], "rev-parse", "HEAD")
    except (OSError, subprocess.CalledProcessError):
        if isolated:
            raise ValueError("--worktree needs a Git repository with a commit") from None
    if isolated:
        branch = "relay/" + task["id"]
        path = state.directory() / "trees" / task["id"]
        git(task["cwd"], "worktree", "add", "-b", branch, str(path), task["base"])
        task.update(repo=task["cwd"], cwd=str(path), branch=branch)
    if task.get("protect"):
        try:
            task["baseline"] = protect.snapshot(task)
        except (ValueError, OSError):
            # No worker has started. Only remove a clean tree and merged branch.
            if isolated:
                git(task["repo"], "worktree", "remove", task["cwd"])
                git(task["repo"], "branch", "-d", task["branch"])
            raise


def changes(task):
    if not task.get("base"):
        return ""
    cwd = task["cwd"]
    tracked = git(cwd, "diff", "--stat", task["base"])
    new = git(cwd, "ls-files", "--others", "--exclude-standard")
    return (tracked + "\n" + new).strip()[-1500:]


def finish(task):
    if task.get("branch"):
        cwd = task["cwd"]
        if Path(cwd).exists():
            if git(cwd, "branch", "--show-current") != task["branch"]:
                raise ValueError("worker switched branches, inspect the worktree")
            git(cwd, "add", "-A")
            if git(cwd, "diff", "--cached", "--name-only"):
                git(cwd, "commit", "-m", "Complete relay task " + task["id"])
            git(task["repo"], "worktree", "remove", cwd)
        print("Review branch", task["branch"])
    task["status"] = "passed"
    state.save(task)
    return 0
