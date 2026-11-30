import csv
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from capacity import load, users_in


class CapacityTests(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def write_results(self, name, elapsed, success=True):
        path = self.root / name
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["timeStamp", "elapsed", "label", "success"])
            writer.writerow([1000, elapsed, "Search", str(success).lower()])
        return path

    def run_capacity(self, *args):
        env = os.environ.copy()
        env.pop("GITHUB_STEP_SUMMARY", None)
        env["PYTHONIOENCODING"] = "utf-8"

        return subprocess.run(
            [
                sys.executable,
                str(Path(__file__).with_name("capacity.py")),
                "--steps",
                str(self.root / "stress-*.jtl"),
                *args,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
        )

    def test_extract_user_count(self):
        self.assertEqual(
            users_in(self.root / "stress-100.jtl"), 100
        )

    def test_reject_invalid_step_filename(self):
        with self.assertRaises(SystemExit):
            users_in(self.root / "stress-invalid.jtl")

    def test_reject_empty_results(self):
        path = self.root / "empty.jtl"
        path.write_text(
            "timeStamp,elapsed,label,success\n",
            encoding="utf-8",
        )

        with self.assertRaisesRegex(SystemExit, "no samples"):
            load(path)

    def test_capacity_and_saturation(self):
        self.write_results("stress-100.jtl", 300)
        self.write_results("stress-50.jtl", 100)

        result = self.run_capacity("--p95-limit", "200")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("50 concurrent users", result.stdout)
        self.assertIn("first exceeded at 100 users", result.stdout)
        self.assertIn("going from 50 to 100 users", result.stdout)

    def test_smallest_step_error_fails_gate(self):
        self.write_results("stress-50.jtl", 100, success=False)

        result = self.run_capacity()

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            "Gate failed: errors at 50 users", result.stdout
        )

    def test_spike_error_fails_gate(self):
        self.write_results("stress-50.jtl", 100)
        spike = self.write_results(
            "spike.jtl", 100, success=False
        )

        result = self.run_capacity("--spike", str(spike))

        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(
            "Gate failed: errors during the spike", result.stdout
        )


if __name__ == "__main__":
    unittest.main()
