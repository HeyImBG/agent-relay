#!/bin/sh
set -eu

script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
repository_root=$(CDPATH= cd -- "$script_dir/../.." && pwd)
temporary_root=$(mktemp -d)
cleanup() {
    rm -rf "$temporary_root"
}
trap cleanup EXIT HUP INT TERM

case "${1:-}" in
    "") dry_run=false ;;
    --dry-run) dry_run=true ;;
    *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

cp -R "$script_dir/project" "$temporary_root/project"
cp "${RELAY_CONFIG:-$script_dir/relay.toml}" "$temporary_root/project/relay.toml"
cp "$script_dir/agy-worker.sh" "$temporary_root/project/"
chmod +x "$temporary_root/project/agy-worker.sh"
cd "$temporary_root/project"
git init -q
git add .
git -c user.name=Example -c user.email=example.invalid commit -qm "Initial example"

echo "Failing test before the worker"
set +e
python3 -m unittest discover -s tests -v
before=$?
set -e
if [ "$before" -eq 0 ]; then
    echo "the example test unexpectedly passed before the worker" >&2
    exit 1
fi

if "$dry_run"; then
    PATH="$repository_root/tests:$PATH"
    export PATH
fi
export PYTHONPATH="$repository_root${PYTHONPATH:+:$PYTHONPATH}"
export RELAY_HOME="$temporary_root/relay-home"

python3 -m relay run \
    "Fix the CSV reader so its header works when the file has a UTF-8 BOM. Keep the tests passing." \
    --config relay.toml \
    --verify "python3 -m unittest discover -s tests" \
    --step "BOM header::python3 -m unittest tests.test_reader.CsvReaderTests.test_bom_header"

echo "Diff after the worker"
git diff HEAD
echo "Passing test after the worker"
python3 -m unittest discover -s tests -v
