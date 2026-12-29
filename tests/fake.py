"""Small executable worker used by the CLI tests."""
import os
from pathlib import Path
import subprocess
import sys
import time

prompt = sys.stdin.read()
model, effort = sys.argv[1:]
with Path("calls").open("a") as log:
    print(model, effort, file=log)
Path("prompt").write_text(prompt)
if model == "rewrite":
    Path("tests/check").write_text("touch ran; exit 0")
if model in ("denied", "denied-done"):
    if model == "denied-done":
        Path("done").touch()
    print('agy: no output produced — a tool required the "read_file" permission that headless mode cannot prompt for, so it was auto-denied.')
    raise SystemExit(0)
if model == "rewind":
    sys.stdout.write("x" * 1000000 + "end")
    sys.stdout.seek(0)
if model == "verbose":
    print("x" * 8000000, "last line")
if model == "killed":
    Path("done").write_text("partial")
    os.kill(os.getpid(), 9)
if model == "stuck":
    print("Done!")
elif model == "partial":
    if Path("title").exists():
        Path("done").touch()
    else:
        Path("title").touch()
elif model == "limited":
    Path("title").touch()
    print("Saved the title")
    sys.exit(75)
elif model == "slow" or (model == "interrupted" and not Path("child").exists()):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    Path("child").write_text(str(child.pid))
    time.sleep(120)
else:
    Path("done").touch()
