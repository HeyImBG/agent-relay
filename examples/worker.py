"""Deterministic stand-ins for two CLIs, including a mid-task quota stop."""
from pathlib import Path
import sys

prompt = sys.stdin.read()
page = Path("page.txt")
if sys.argv[1] == "writer":
    page.write_text("A small example\n")
    print("Title is in place.")
    sys.exit(75)

if "Title is in place." in prompt and "ended with quota" in prompt:
    with page.open("a") as output:
        output.write("Two workers finished one page.\n")
