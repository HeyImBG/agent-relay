#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
demo=$(mktemp -d)
trap 'rm -rf "$demo"' EXIT
cp "$root/examples/worker.py" "$demo/"
cd "$demo"
PYTHONPATH="$root" RELAY_HOME="$demo/state" python3 -m relay run \
  --config "$root/examples/demo.toml" --verify 'test "$(wc -l < page.txt)" -eq 2' \
  --step 'title::grep -qx "A small example" page.txt' \
  --step 'body::grep -q "Two workers" page.txt' 'Write a title and one sentence.'
cat page.txt
