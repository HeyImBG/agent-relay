import argparse
import os
from pathlib import Path
import secrets
import subprocess
import sys

from . import display, engine, protect, report, selection, state, workspace


def positive(value):
    seconds = int(value)
    if seconds < 1:
        raise argparse.ArgumentTypeError("expected positive seconds")
    return seconds


def step(value):
    name, _, command = value.partition("::")
    if not name.strip() or not command.strip():
        raise argparse.ArgumentTypeError("expected name::command")
    return [name.strip(), command]


def arguments():
    parser = argparse.ArgumentParser(description="Run and verify one task with configured workers.")
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run")
    run.add_argument("text")
    run.add_argument("--config", type=Path, default=Path("relay.toml"))
    run.add_argument("--verify", required=True)
    run.add_argument("--step", action="append", type=step, default=[], dest="steps")
    run.add_argument("--difficulty", type=int, choices=range(1, 5), default=2)
    run.add_argument("--category", default="general")
    run.add_argument("--timeout", type=positive, default=1500)
    run.add_argument("--check-timeout", type=positive, default=120)
    run.add_argument("--protect", action="append", default=[], metavar="PATH")
    run.add_argument("--worktree", action="store_true")
    commands.add_parser("list")
    commands.add_parser("report").add_argument("--html", action="store_true")
    commands.add_parser("show").add_argument("id")
    commands.add_parser("resume").add_argument("id")
    review = commands.add_parser("review")
    review.add_argument("id")
    review.add_argument("verdict", choices=("pass", "fail", "invalid"))
    return parser.parse_args()


def dispatch():
    args = arguments()
    if args.action == "report":
        return report.report(args.html)
    if args.action == "list":
        return display.listing()
    if args.action == "show":
        return display.show(state.load(args.id))
    if args.action == "run":
        if not args.text.strip() or not args.verify.strip():
            raise ValueError("task and verification command cannot be empty")
        if len(dict(args.steps)) != len(args.steps):
            raise ValueError("step names must be unique")
        config = selection.read_config(args.config)
        args.protect = protect.paths(config.get("protect", [])) + protect.paths(args.protect)
        args.id = secrets.token_hex(6)
    with state.locked(args.id):
        if args.action == "run":
            task = dict(vars(args), config=str(args.config.resolve()), cwd=os.getcwd(),
                        status="new", attempts=[], floor=0)
            workspace.prepare(task, args.worktree)
            if task["protect"]:
                task["baseline"] = protect.snapshot(task)
            state.save(task)
        else:
            task = state.load(args.id)
        if args.action == "review":
            if task["status"] != "passed" and not (
                    task["status"] == "failed" and args.verdict == "invalid"):
                raise ValueError("review a verified task or mark a failed task invalid")
            task["review"] = args.verdict
            state.save(task)
            return 0
        print("Task", args.id, flush=True)
        return engine.execute(task)


def main():
    os.umask(0o077)
    try:
        return dispatch()
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        print("relay:", getattr(error, "stderr", None) or error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
