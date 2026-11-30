import csv
from pathlib import Path
import tempfile
import unittest

from summarize import summarize


class AggregationTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def write_results(self, name, rows):
        path = self.root / name

        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["timeStamp", "elapsed", "label", "success"])
            writer.writerows(rows)

        return path

    def test_multiple_files_are_merged_by_label(self):
        first = self.write_results("first.jtl", [
            [1000, 100, "Search", "true"],
            [1100, 200, "Create", "true"],
        ])

        second = self.write_results("second.jtl", [
            [1300, 300, "Search", "false"],
        ])

        results = summarize([first, second])

        self.assertEqual(set(results), {"Search", "Create"})
        self.assertEqual(results["Search"]["samples"], 2)
        self.assertEqual(results["Search"]["avg"], 200)
        self.assertEqual(results["Search"]["error_pct"], 50)
        self.assertEqual(results["Create"]["samples"], 1)
        self.assertEqual(results["Create"]["error_pct"], 0)

    def test_header_only_file_has_no_metrics(self):
        path = self.write_results("empty.jtl", [])

        self.assertEqual(summarize([path]), {})

    def test_success_flag_is_case_insensitive(self):
        path = self.write_results("success.jtl", [
            [1000, 100, "Search", "TRUE"],
            [1200, 100, "Search", "True"],
            [1400, 100, "Search", "FALSE"],
        ])

        self.assertAlmostEqual(
            summarize([path])["Search"]["error_pct"],
            100 / 3,
        )

    def test_zero_duration_avoids_division_by_zero(self):
        path = self.write_results("zero.jtl", [
            [1000, 0, "Search", "true"]
        ])

        result = summarize([path])["Search"]

        self.assertEqual(result["p95"], 0)
        self.assertEqual(result["throughput"], 1000)


if __name__ == "__main__":
    unittest.main()
