"""Rank configured workers using comparable outcomes and current availability."""
from pathlib import Path
import sys
import time
import tomllib

from . import process, state


def read_config(path):
    config = tomllib.loads(path.read_text())
    workers = config.get("workers")
    if not isinstance(workers, list) or not workers:
        raise ValueError("configure at least one [[workers]] table")
    if not isinstance(config.get("quota", {}), dict):
        raise ValueError("quota must be a table keyed by provider")
    names = set()
    for worker in workers:
        if not isinstance(worker, dict):
            raise ValueError("each worker must be a table")
        for key in ("name", "provider", "model"):
            if not isinstance(worker.get(key), str) or not worker[key].strip() or "\0" in worker[key]:
                raise ValueError(f"worker needs a {key}")
        if worker["name"] in names:
            raise ValueError("worker names must be unique")
        names.add(worker["name"])
        if type(worker.get("strength")) is not int or worker["strength"] < 1:
            raise ValueError("strength must be a positive integer")
        if not argv(worker.get("command")):
            raise ValueError("command must be an array of arguments")
        if not argv(worker.get("efforts")) or len(worker["efforts"]) != 4:
            raise ValueError("provide one effort for each difficulty")
        prior = worker.get("prior")
        if not isinstance(prior, list) or len(prior) != 4 or not all(
                type(p) in (float, int) and 0 <= p <= 1 for p in prior):
            raise ValueError("provide four success priors between zero and one")
    for probe in config.get("quota", {}).values():
        if probe != "codex" and not argv(probe):
            raise ValueError("quota probe must be an argument array or 'codex'")
    return config


def argv(value):
    return isinstance(value, list) and bool(value) and all(isinstance(s, str) and s and "\0" not in s for s in value)


def quota(task, probe):
    if probe == "codex":
        probe = [sys.executable, "-I", str(Path(__file__).with_name("codex_quota.py"))]
    code, output = process.run(task, probe, 10, cwd=Path(task["config"]).parent)
    try:
        left = float(output)
    except ValueError:
        return None
    return left if code == 0 and 0 <= left <= 100 else None


def score(worker, task, past):
    # Four prior observations soften the effect of a single review.
    total = 4
    wins = total * worker["prior"][task["difficulty"] - 1]
    now = time.time()
    for old in past:
        weight = 1 if old["category"] == task["category"] else 0.3
        weight *= 0.5 ** abs(old["difficulty"] - task["difficulty"])
        for attempt in old["attempts"]:
            if any(attempt[k] != worker[k] for k in ("name", "provider", "model")):
                continue
            if attempt["result"] in ("quota", "unavailable"):
                continue
            evidence = weight * 0.5 ** (max(0, now - attempt["at"]) / (30 * 86400))
            total += evidence
            if attempt["result"] == "passed" and old.get("review") != "fail":
                wins += evidence
    return wins / total


def choose(task, config, blocked):
    past = list(state.history())
    readings = {}
    choices = []
    for worker in config["workers"]:
        provider = worker["provider"]
        if provider in blocked or worker["strength"] <= task["floor"]:
            continue
        probe = config.get("quota", {}).get(provider)
        if probe and provider not in readings:
            readings[provider] = quota(task, probe)
        left = readings.get(provider)
        if left is not None and left < 3:
            continue
        minimum = (3, 10, 20, 20)[task["difficulty"] - 1]
        tight = left is not None and left < minimum
        penalty = 0 if left is None else 0.2 * (1 - left / 100)
        choices.append((not tight, score(worker, task, past) - penalty, worker))
    if choices:
        return max(choices, key=lambda row: row[:2])[2]
