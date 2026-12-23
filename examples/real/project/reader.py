"""Read records from a CSV file."""

import csv


def read_rows(path):
    """Return CSV records as dictionaries keyed by the header row."""
    with open(path, newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))
