"""Regression tests for JMeter reporting and performance gates."""

import csv
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from capacity import load
from summarize import percentile, summarize


class ReportingTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.jtl = Path(self.directory.name) / "results.jtl"

        with self.jtl.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["timeStamp", "elapsed", "label", "success"])
            writer.writerows([
                [1000, 100, "Search", "true"],
                [1200, 200, "Search", "true"],
                [1500, 300, "Search", "false"],
                [1800, 200, "Search", "true"],
            ])

    def test_nearest_rank_percentiles(self):
        values = list(range(1, 101))

        for pct, expected in [(50, 50), (90, 90), (95, 95), (99, 99)]:
            with self.subTest(percentile=pct):
                self.assertEqual(percentile(values, pct), expected)

    def test_summary_metrics(self):
        stats = summarize([self.jtl])["Search"]

        self.assertEqual(stats["samples"], 4)
        self.assertEqual(stats["avg"], 200)
        self.assertEqual(stats["p95"], 300)
        self.assertEqual(stats["error_pct"], 25)
        self.assertAlmostEqual(stats["throughput"], 4.0)

    def test_capacity_metrics_match_summary(self):
        summary = summarize([self.jtl])["Search"]
        capacity = load(self.jtl)

        for metric in ("samples", "p95", "p99", "max", "throughput", "error_pct"):
            with self.subTest(metric=metric):
                self.assertEqual(capacity[metric], summary[metric])

    def run_gate(self, gate):
        env = os.environ.copy()
        env.pop("GITHUB_STEP_SUMMARY", None)

        return subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("summarize.py")),
                "--run",
                f"Run={self.jtl}",
                "--gate",
                gate,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env={**env, "PYTHONIOENCODING": "utf-8"},
        )

    def test_gate_passes_at_limit(self):
        result = self.run_gate("Run:Search:p95:300")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Gate passed", result.stdout)

    def test_gate_fails_above_limit(self):
        result = self.run_gate("Run:Search:p95:299")

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("Gate failed", result.stdout)

    def test_gate_fails_when_request_is_missing(self):
        result = self.run_gate("Run:Missing:p95:300")

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("no data", result.stdout)


if __name__ == "__main__":
    unittest.main()
