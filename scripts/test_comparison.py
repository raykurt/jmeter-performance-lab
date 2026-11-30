import unittest

from summarize import comparison


class ComparisonTests(unittest.TestCase):

    def test_single_run_has_no_comparison(self):
        results = {
            "Before": {
                "Search": {"p95": 100}
            }
        }

        self.assertEqual(comparison(results), "")

    def test_faster_response(self):
        results = {
            "Before": {"Search": {"p95": 400}},
            "After": {"Search": {"p95": 100}},
        }

        self.assertIn(
            "| Search | 400 ms | 100 ms | 4x faster |",
            comparison(results),
        )

    def test_slower_response(self):
        results = {
            "Before": {"Search": {"p95": 100}},
            "After": {"Search": {"p95": 150}},
        }

        self.assertIn(
            "| Search | 100 ms | 150 ms | 50% slower |",
            comparison(results),
        )

    def test_unchanged_response(self):
        results = {
            "Before": {"Search": {"p95": 100}},
            "After": {"Search": {"p95": 100}},
        }

        self.assertIn(
            "| Search | 100 ms | 100 ms | no change |",
            comparison(results),
        )

    def test_only_common_labels_are_compared(self):
        results = {
            "Before": {
                "Search": {"p95": 200},
                "Old request": {"p95": 100},
            },
            "After": {
                "Search": {"p95": 100},
                "New request": {"p95": 50},
            },
        }

        report = comparison(results)

        self.assertIn("| Search |", report)
        self.assertNotIn("Old request", report)
        self.assertNotIn("New request", report)


if __name__ == "__main__":
    unittest.main()
