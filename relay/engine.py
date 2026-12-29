"""A worker's report is context. Only verification can complete a task."""
from pathlib import Path
import re
import time

from . import process, protect, selection, state, workspace

QUOTA_ERROR = re.compile(r"usage limit|quota exceeded|rate limit reached", re.I)
PERMISSION_ERROR = re.compile(r"(?:no output produced.*permission|permission check failed).*auto-denied", re.I | re.S)


def check(task, command):
    code, text = process.run(task, ["/bin/sh", "-c", command], task["check_timeout"])
    return code == 0, "check timed out" if code is None else text


def steps(task):
    results = {}
    for name, command in task["steps"]:
        ok, text = check(task, command)
        results[name] = {"passed": ok, "error": "" if ok else text[-400:]}
    return results


def passed(results):
    return sum(row["passed"] for row in results.values())


def handover(task):
    parts = [task["text"], "Verify with: " + task["verify"],
             "Keep working changes. Do not weaken the checks. Report what you changed."]
    if task.get("protect"):
        parts.append("Do not change these paths: " + ", ".join(task["protect"]))
    if task.get("interrupted"):
        parts.append("The previous run was interrupted. Inspect partial work before continuing.")
    for name, command in task["steps"]:
        step = task["progress"][name]
        status = "passed" if step["passed"] else "failed: " + step["error"]
        parts.append(f"{name} ({command}) {status}")
    changed = workspace.changes(task)
    if changed:
        parts.append("Changed files:\n" + changed)
    for attempt in task["attempts"][-4:]:
        parts.append(f"{attempt['name']} ended with {attempt['result']}.\n"
                     f"Report: {attempt['output'][-1200:]}\nCheck: {attempt['check'][-2000:]}")
    return "\n\n".join(parts)


def attempt(task, worker, retry):
    effort = worker["efforts"][task["difficulty"] - 1]
    command = [arg.replace("{model}", worker["model"]).replace("{effort}", effort)
               for arg in worker["command"]]
    seconds = task["timeout"]
    if retry and task["attempts"][-1]["result"] == "timeout":
        seconds *= 2
    print(f"Trying {worker['name']} ({worker['model']}, {effort})", flush=True)
    task["current_worker"] = worker["name"]
    code, output = process.run(task, command, seconds, handover(task))
    task["interrupted"] = False
    before = passed(task["progress"])
    violation = protect.changed(task)
    unavailable = bool(PERMISSION_ERROR.search(output)) and not workspace.changes(task)
    if not violation and not unavailable:
        ok, detail = check(task, task["verify"])
        task["progress"] = steps(task)
        violation = protect.changed(task)
    elif unavailable:
        ok, detail = False, "worker reported denied permissions and made no changes"
    count = passed(task["progress"])
    total = len(task["steps"])
    if violation:
        result, detail = "protected", violation
    elif unavailable:
        result = "unavailable"
    elif code is not None and code < 0:
        result = "killed"
    elif code == 127:
        result = "unavailable"
    elif code == 75 or (code and QUOTA_ERROR.search(output)):
        result = "quota"
    elif code is None:
        result = "timeout"
    elif ok and count == total:
        result = "passed"
    else:
        result = "failed"
    task.pop("current_worker")
    record = {key: worker[key] for key in ("name", "provider", "model", "strength")}
    task["attempts"].append(dict(record, effort=effort, at=time.time(), result=result,
                                 code=code, output=output, check=detail, before=before, after=count))
    print(result + (f" ({count}/{total} steps)" if total else ""), flush=True)
    return result, count > before or not total


def stop_protected(task, reason):
    task.update(status="failed", reason=reason)
    state.save(task)
    print(reason)
    return 3


def execute(task):
    process.recover(task)
    task.pop("current_worker", None)
    if task["status"] in ("new", "running", "paused", "verified") and Path(task["cwd"]).exists():
        if reason := protect.changed(task):
            return stop_protected(task, reason)
    if task["status"] == "verified":
        return workspace.finish(task)
    if task["status"] not in ("new", "running", "paused"):
        raise ValueError("task already finished")
    config = selection.read_config(Path(task["config"]))
    task["interrupted"] = task["status"] == "running"
    task["status"] = "running"
    state.save(task)
    task["progress"] = steps(task)
    if reason := protect.changed(task):
        return stop_protected(task, reason)
    blocked = set()
    while worker := selection.choose(task, config, blocked):
        for retry in (False, True):
            result, progress = attempt(task, worker, retry)
            if result == "protected":
                return stop_protected(task, task["attempts"][-1]["check"])
            if result == "passed":
                task["status"] = "verified"
                state.save(task)
                return workspace.finish(task)
            if result in ("quota", "unavailable"):
                blocked.add(worker["provider"])
                break
            if retry or not progress:
                task["floor"] = worker["strength"]
                break
            state.save(task)
        state.save(task)
    stronger = any(w["strength"] > task["floor"] for w in config["workers"])
    task["status"] = "paused" if stronger else "failed"
    state.save(task)
    print("No worker available. Resume later." if stronger else "No stronger worker remains.")
    return 4 if stronger else 3
