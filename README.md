# agent-relay

Hand one task and a shell check to a worker CLI. If the check fails, the next
attempt gets the files, failed checks and previous reports. This is useful
when a quota runs out halfway through an edit or a worker claims success
before the tests pass. You supply the plan and decide what counts as done.

## Try it offline

Linux, Python 3.11+ and a POSIX shell. Git is needed for change summaries and
isolated worktrees. No Python dependencies or AI account are needed for the demo.

```sh
./demo.sh
python3 -m unittest discover -v
```

One run of the demo (the task ID changes on each run):

```text
Task 8cb9d1c9a102
Trying draft (writer, medium)
quota (1/2 steps)
Trying finish (editor, medium)
passed (2/2 steps)
A small example
Two workers finished one page.
```

The first script writes a title and exits with a quota signal. The second
reads the handover and finishes the same file. The temporary directory and
demo history are removed on exit.

## Use your own workers

From this checkout, set `export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"`.
Copy [examples/relay.toml](examples/relay.toml) to your project, replace the
illustrative commands and models, then run from that project. For a complete
configuration using installed Codex and Antigravity CLIs, see the [real
example](examples/real/relay.toml) and its [runner](examples/real/run.sh):

```sh
python3 -m relay run 'Read UTF-8 CSV headers with a BOM in reader.py' \
  --verify 'python3 -m unittest discover' \
  --step 'BOM header::python3 -m unittest tests.test_reader.CsvReaderTests.test_bom_header' \
  --category parsing --difficulty 2 --worktree
```

A worker receives the prompt on stdin in the task directory. The command
is an argument array with optional `{model}` and `{effort}` replacements.
Adapt other interfaces with a wrapper. Exit 75 signals exhausted quota.
A nonzero exit with a recognized quota message also triggers handover.
Exit 127 indicates a missing command. A worker killed by a signal fails the attempt.
Other ordinary exits are judged by
the checks, including when a worker reports failure after applying a fix.

Save the printed ID. For example, with the ID from your run in `id`:

```sh
python3 -m relay resume "$id"          # after interruption or quota reset
git diff HEAD...relay/"$id"            # after a successful isolated run
python3 -m relay review "$id" pass     # or fail, or invalid
```

## Find and inspect tasks

`python3 -m relay list` shows unfinished and finished tasks, newest update
first. Here is a run against an older snapshot, which uses the file's
modification time for the update time.

```text
ID            Updated (UTC)        Status     Steps  Attempts  Worker  Task
c6590785af1f  2026-12-28 23:57:27  passed     1/1           2  finish  Write a page
```

`python3 -m relay show "$id"` adds step results, attempt times (UTC), models,
failed check excerpts and the review verdict. A dash means no named steps
or no worker yet. The worker is the current or most recent one. Status is
the last saved state, so an interrupted task may still say `running`.
Resume refuses a second controller for the same task. History views skip
unreadable snapshots with a warning and leave them on disk.

## Compare results

```sh
python3 -m relay report
python3 -m relay report --html > results.html
```

Open the dark HTML page offline. It has no scripts or external resources.
Both formats use completed tasks and the latest review. An invalid review
removes the task. A failed review counts as a failure. Category and
difficulty count each task once, even after a handover. Each worker
(name, provider, model) gets one result per task it tried, based on its
last attempt excluding quota and unavailable exits. Several workers can
therefore appear for the same task. A dash hides rates below three tasks.
These are raw outcomes from different assignments, not a controlled comparison.

## Detect changes to checks

Set `protect = ["tests/test_reader.py"]` at the top of the TOML file, before
any tables. Each `--protect PATH` on `run` adds a path. Use literal files or
directories relative to the task directory. No globs, symlinks or special
files. Directories include **all** descendants, even ignored files. For Python
tests, protect individual source files or disable bytecode writes with
`PYTHONDONTWRITEBYTECODE=1` to avoid cache changes.

Relay saves contents as hashes and records file modes before the first
check. It compares against that same baseline on resume, after workers and
after checks. Adding, deleting or changing a protected path stops the task
(exit 3) and identifies the path. Relay skips verification if it detects a
change after a worker. It leaves edits for inspection. Fix the files and
start a new task. This also catches changes by checks or other processes.
It cannot catch edits undone between comparisons or prevent a worker with
your permissions from changing state.

## A real run

The real example fixes a small CSV reader bug with OpenAI Codex and Google's
Antigravity CLI (`agy`). Both CLIs must be installed and signed in. A real run
uses your agent quota, so keep the task small and review the diff and checks.

```sh
./examples/real/run.sh            # --dry-run uses offline stand-ins instead
```

Output of one real run on 24 December 2026, without the test details:

```text
Trying codex (gpt-6.2-sol, medium)
passed (1/1 steps)
Diff after the worker
-    with open(path, newline="", encoding="utf-8") as source:
+    with open(path, newline="", encoding="utf-8-sig") as source:
```

Antigravity (`gemini-4-neon`, medium) made the same change when it went first.
This task is small enough for one attempt, so neither run shows a handover.
The offline demo above does.

## Decisions and limits

- Difficulty (1 to 4, default 2) selects an effort and starting success
  estimate. Each result updates the estimate for that worker and model.
  Similar tasks and recent attempts carry more weight. A failed review
  reverses a verified success. The last review wins. Invalid tasks and
  availability failures carry no weight.
- The verification command and every named step must exit zero. Progress
  earns one retry. Without steps the worker gets one retry by default.
  A timeout doubles the worker budget on retry. Failure moves to a strictly
  stronger worker. Quota exhaustion skips the provider for this invocation.
- Quota probes are optional. A command in `[quota]` runs from the config
  directory and prints a percentage remaining. The `"codex"` adapter queries
  the installed CLI's app server for its five-hour and weekly windows.
  This interface can change. A missing command, stale or malformed reading,
  or ten-second timeout means unknown. Unknown providers stay eligible.
  Below 3% a provider sits out. Low balances reduce priority, particularly
  for harder tasks. Estimates cannot reserve capacity or predict a reset.
- Exit 0 means verified, 2 a usage or setup error, 3 no stronger worker
  left or a protected path changed, 4 paused for availability. Resume uses the original directory and
  config path. A process guard kills the group on timeout or controller
  death. A killed attempt may run again. Commands must tolerate partial
  work. Processes that detach into another session can survive.
- `--worktree` starts at committed HEAD. On success relay stages all
  nonignored changes, commits them and leaves a review branch. Unfinished
  trees stay under the state directory for inspection. Without this flag,
  workers edit the current checkout directly.

## Safety

Workers, probes, Git hooks and shell checks run with **your permissions**.
Use trusted configuration and disposable environments. A worktree shares
Git history and does not sandbox commands. Review the diff and the checks
before merging. Output and filenames may appear in later prompts sent to
other providers. Keep secrets out of tasks, files and logs. Private task
snapshots in `~/.local/state/agent-relay` (override with `RELAY_HOME`)
contain prompts, commands, paths and output excerpts. Keep this directory
outside your project and delete old snapshots when no longer needed.

## License

MIT. See [LICENSE](LICENSE).
