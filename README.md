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

The [test workflow](.github/workflows/tests.yml) runs the offline suite and
checks the installed command on Linux with Python 3.11 through 3.15.

One run of the demo (the task ID changes on each run):

```text
Task 308554412862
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

## Install the CLI

From the checkout, run `uv tool install .` or `pipx install .` and make
sure the tool's bin directory is on your PATH. Both install the `relay`
command. The package uses only the Python standard library at runtime.
You can also run `python3 -m relay` from the checkout.

Try the installed command with the bundled CSV project and **offline**
stand-ins. Run this in a fresh shell from the checkout. The Git worktree
starts at a commit, so include the project files and any worker scripts
in that commit. The temporary directory stays around for inspection.

```sh
example=$(mktemp -d)
cp -R examples/real/project "$example/project"
cp examples/real/relay.toml examples/real/agy-worker.sh "$example/project/"
export PATH="$PWD/tests:$PATH" RELAY_HOME="$example/state"
cd "$example/project"
git init -q
git config user.name Example
git config user.email example.invalid
git add .
git commit -qm "Initial CSV reader"
relay run 'Read UTF-8 CSV headers with a BOM in reader.py' \
  --verify 'python3 -m unittest discover' \
  --step 'BOM header::python3 -m unittest tests.test_reader.CsvReaderTests.test_bom_header' \
  --category parsing --difficulty 2 --protect tests/test_reader.py --worktree
```

Save the printed ID in `id`. After a successful isolated run, inspect the
diff and record your review. Use `fail` for a bad fix or `invalid` to
exclude an unsuitable task.

```sh
id=$(relay list | awk 'NR == 2 {print $1}')
relay show "$id"
git diff HEAD...relay/"$id"
relay review "$id" pass
```

If interrupted or paused for quota, use `relay resume "$id"` before review.
Keep the shell open to inspect the task and compare results below. Exit it
when done so the stand-ins no longer shadow installed CLIs.

## Use your own workers

Copy [examples/relay.toml](examples/relay.toml) to your project, replace the
illustrative commands and models, then run from that project. For a complete
configuration using installed Codex and Antigravity CLIs, see the [real
example](examples/real/relay.toml) and its [runner](examples/real/run.sh).

The bundled Antigravity wrapper passes session-only settings to `agy`. It grants
`read_file`, `write_file` and `edit_file` for the current task directory, plus
`read_file` for explicit absolute paths found in the prompt, such as an external
verification script. It allowlists only `python3`, `ls`, `cat` and `git` commands.
Those grants let headless workers inspect the verifier and edit the task while
keeping access narrow. The wrapper does not use `--dangerously-skip-permissions`.

A worker receives the prompt on stdin in the task directory. The command
is an argument array with optional `{model}` and `{effort}` replacements.
Adapt other interfaces with a wrapper. Exit 75 signals exhausted quota.
A nonzero exit with a recognized quota message also triggers handover.
Exit 127 indicates a missing command. A worker killed by a signal fails the attempt.
Checks decide other ordinary exits, including when a worker reports failure
after applying a fix.

## Find and inspect tasks

`relay list` shows unfinished and finished tasks, newest update
first. Here is a run against an older snapshot, which uses the file's
modification time for the update time.

```text
ID            Updated (UTC)        Status     Steps  Attempts  Worker  Task
c6590785af1f  2026-12-28 23:57:27  passed     1/1           2  finish  Write a page
```

`relay show "$id"` adds step results, attempt times (UTC), models,
failed check excerpts and the review verdict. A dash means no named steps
or no worker yet. The worker is the current or most recent one. Status is
the last saved state, so an interrupted task may still say `running`.
Resume refuses a second controller for the same task. History views skip
unreadable snapshots with a warning and leave them on disk.

## Compare results

```sh
relay report
relay report --html > results.html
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

## CSV example

From the checkout, reproduce the CSV fix with offline stand-ins for OpenAI
Codex and Google’s Antigravity CLI (`agy`). A live run requires installed,
signed-in CLIs, uses your quota and can change files. Review the diff and checks.

```sh
./examples/real/run.sh --dry-run
```

Excerpt from an offline run with the bundled stand-in:

```text
Trying codex (gpt-6.2-sol, medium)
passed (1/1 steps)
Diff after the worker
-    with open(path, newline="", encoding="utf-8") as source:
+    with open(path, newline="", encoding="utf-8-sig") as source:
```

Omit `--dry-run` only to use real workers. For the original live run notes,
see `git show 24a330e:README.md`.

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
  left or a protected path changed, 4 paused for availability. Resume uses
  the original directory and config path. A process guard kills the group
  on timeout or controller death. A killed attempt may run again. Commands must tolerate partial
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
