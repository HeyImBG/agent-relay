#!/bin/sh
# The relay sends the prompt on stdin. agy takes it as an argument.
set -eu
exec agy --print "$(cat)" --model "$1" --mode accept-edits --sandbox
