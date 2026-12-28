"""Read-only views of task snapshots."""
from datetime import datetime, timezone

from . import state


def timestamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def progress(task):
    if not task["steps"]:
        return "-"
    done = sum(row["passed"] for row in task.get("progress", {}).values())
    return f"{done}/{len(task['steps'])}"


def worker(task):
    if task.get("current_worker"):
        return task["current_worker"]
    return task["attempts"][-1]["name"] if task["attempts"] else "-"


def listing():
    tasks = sorted(state.snapshots(), key=lambda t: t["updated"], reverse=True)
    if not tasks:
        print("No tasks.")
        return
    print("ID            Updated (UTC)        Status     Steps  Attempts  Worker  Task")
    for task in tasks:
        title = " ".join(task["text"].split())[:60]
        print(f"{task['id']}  {timestamp(task['updated'])}  {task['status']:<9}  "
              f"{progress(task):<5}  {len(task['attempts']):>8}  {worker(task)}  {title}")


def show(task):
    print(f"Task {task['id']}  {task['status']}  {task['text']}")
    print(f"Updated: {timestamp(task['updated'])} UTC  Worker: {worker(task)}")
    print(f"Category: {task['category']}  Difficulty: {task['difficulty']}")
    print(f"Directory: {task['cwd']}")
    if task.get("branch"):
        print("Branch:", task["branch"])
    if task.get("reason"):
        print(task["reason"])
    if task.get("review"):
        print("Review:", task["review"])
    print("Steps:", progress(task))
    for name, _ in task["steps"]:
        row = task.get("progress", {}).get(name)
        status = "pending" if not row else "passed" if row["passed"] else "failed"
        print(f"  {status}  {name}")
    print("Attempts:", len(task["attempts"]))
    for row in task["attempts"]:
        print(f"  {timestamp(row['at'])} UTC  {row['name']} ({row['model']})  {row['result']}")
        if row["check"] and row["result"] not in ("passed", "protected"):
            print(row["check"][-400:])
