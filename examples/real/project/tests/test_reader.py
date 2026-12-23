import tempfile
import unittest
from pathlib import Path

from reader import read_rows


class CsvReaderTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "records.csv"

    def test_bom_header(self):
        self.path.write_bytes(
            b"\xef\xbb\xbflabel,amount\nwest,7\n"
        )
        self.assertEqual(read_rows(self.path), [{"label": "west", "amount": "7"}])

    def test_quoted_comma(self):
        self.path.write_text('label,amount\n"east,side",3\n', encoding="utf-8")
        self.assertEqual(
            read_rows(self.path), [{"label": "east,side", "amount": "3"}]
        )
