"""Run inside the new process group. EOF means the controller disappeared."""
import os
import select
import signal
import subprocess
import sys


def main():
    fd = int(sys.argv[1])
    # Wait until the controller has saved this process group's identity.
    if not os.read(fd, 1):
        return 125
    try:
        worker = subprocess.Popen(sys.argv[2:])
    except OSError as error:
        print(error, file=sys.stderr)
        return 127
    while worker.poll() is None:
        if select.select([fd], [], [], 0.05)[0]:
            os.killpg(os.getpgrp(), signal.SIGKILL)
    # sys.exit(-9) becomes an ordinary exit 247. Preserve signal deaths.
    if worker.returncode < 0:
        sig = -worker.returncode
        if sig != signal.SIGKILL:
            signal.signal(sig, signal.SIG_DFL)
        os.kill(os.getpid(), sig)
    return worker.returncode


if __name__ == "__main__":
    sys.exit(main())
