"""The same timeout and interruption boundary for agents, checks and probes."""
import contextlib
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

from . import state


def identity(pid):
    try:
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        return [boot, fields[19]]  # field 22, process start time in ticks
    except FileNotFoundError:
        return None


def kill_group(pid):
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pid, signal.SIGKILL)


def recover(task):
    group = task.pop("group", None)
    if group and group["identity"] and identity(group["pid"]) == group["identity"]:
        kill_group(group["pid"])


def run(task, argv, seconds, prompt="", cwd=None):
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output:
        source.write(prompt.encode())
        source.seek(0)
        read_fd, write_fd = os.pipe()
        try:
            # Use an isolated interpreter even if the working directory is untrusted.
            args = [sys.executable, "-I", str(Path(__file__).with_name("guard.py")),
                    str(read_fd), *argv]
            proc = subprocess.Popen(args, cwd=cwd or task["cwd"], stdin=source,
                                    stdout=output, stderr=subprocess.STDOUT,
                                    pass_fds=(read_fd,), start_new_session=True)
        except BaseException:
            os.close(write_fd)
            raise
        finally:
            os.close(read_fd)
        try:
            task["group"] = {"pid": proc.pid, "identity": identity(proc.pid)}
            state.save(task)
            os.write(write_fd, b"1")
            try:
                code = proc.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                code = None
        finally:
            kill_group(proc.pid)
            os.close(write_fd)
            proc.wait(timeout=5)
            task.pop("group", None)
            state.save(task)
        # Mark truncated output so a numeric tail cannot pass as a quota reading.
        size = output.seek(0, os.SEEK_END)
        offset = output.seek(max(0, size - 3000))
        text = output.read(3000).decode(errors="replace").strip()
        return code, "..." + text if offset else text
