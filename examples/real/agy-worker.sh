#!/bin/sh
# The relay sends the prompt on stdin. agy takes it as an argument.
set -eu
prompt=$(cat)
here=$(pwd -P)
settings=$(printf '%s' "$prompt" | python3 -c '
import json
import re
import sys

here = sys.argv[1]
prompt = sys.stdin.read()
allow = [
    f"read_file({here})",
    f"write_file({here})",
    f"edit_file({here})",
    "command(python3)",
    "command(ls)",
    "command(cat)",
    "command(git)",
]
for token in re.findall(r"(?<!\w)/(?:[^\s<>|;]+)", prompt):
    path = token.rstrip(".,:)]}\"")
    if path and path != "/":
        grant = f"read_file({path})"
        if grant not in allow:
            allow.append(grant)
print(json.dumps({"permissions": {"allow": allow}}))
' "$here")
exec agy --print "$prompt" --model "$1" --mode accept-edits --sandbox --settings "$settings"
