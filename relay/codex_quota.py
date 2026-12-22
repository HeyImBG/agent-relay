"""Optional adapter. Emit a single percentage only for a complete, fresh reading."""
import json
import math
import subprocess
import sys
import time


def remaining(result):
    limits = result["rateLimits"]
    windows = [limits["primary"], limits["secondary"]]
    if {w["windowDurationMins"] for w in windows} != {300, 10080}:
        return None
    used = []
    for window in windows:
        value = window["usedPercent"]
        if type(value) not in (int, float) or not 0 <= value <= 100:
            return None
        reset = window["resetsAt"]
        if not math.isfinite(reset) or reset <= time.time():
            return None
        used.append(value)
    return 100 - max(used)


def main():
    messages = [
        {"id": 1, "method": "initialize",
         "params": {"clientInfo": {"name": "agent-relay", "version": "1"}}},
        {"method": "initialized"},
        {"id": 2, "method": "account/rateLimits/read"},
    ]
    with subprocess.Popen(["codex", "--no-daemon", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as server:
        try:
            for msg in messages:
                print(json.dumps(msg), file=server.stdin, flush=True)
            for line in server.stdout:
                reply = json.loads(line)
                if reply.get("id") == 2:
                    percent = remaining(reply["result"])
                    if percent is not None:
                        print(percent)
                        return 0
                    break
        finally:
            server.kill()
    return 1


if __name__ == "__main__":
    sys.exit(main())
