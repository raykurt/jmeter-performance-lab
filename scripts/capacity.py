"""Capacity report for a stepped stress test and a spike test (JMeter .jtl CSV files).

Usage:
  python scripts/capacity.py --steps "results/stress-*.jtl" --spike results/spike.jtl \
                             --p95-limit 200 --max-error-pct 1

Stress step files are named stress-<users>.jtl (e.g. stress-50.jtl = 50 concurrent users).
For every step the report shows throughput, P95, P99 and error rate, then answers three questions:

  * Capacity:   the highest load where P95 <= limit and errors <= limit
  * Saturation: the first step where adding users no longer adds throughput (< 10 % more)
  * Spike:      how the system behaves when 100 users arrive within one second

Exit code 1 (build fails) only when the smallest stress step or the spike test exceeds the error
limit, i.e. when the service breaks under load it is expected to handle. Latency above the limit
at higher steps is the point of a stress test, so it is reported, not failed.
"""
import argparse
import csv
import glob
import os
import re
import sys

from summarize import percentile  # same nearest-rank percentile as the main report


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"{path} has no samples")
    elapsed = sorted(int(r["elapsed"]) for r in rows)
    start = min(int(r["timeStamp"]) for r in rows)
    end = max(int(r["timeStamp"]) + int(r["elapsed"]) for r in rows)
    errors = sum(1 for r in rows if r["success"].lower() != "true")
    return {
        "samples": len(rows),
        "throughput": len(rows) / max((end - start) / 1000, 0.001),
        "p95": percentile(elapsed, 95),
        "p99": percentile(elapsed, 99),
        "max": elapsed[-1],
        "error_pct": 100 * errors / len(rows),
    }


def users_in(path):
    match = re.search(r"stress-(\d+)\.jtl$", os.path.basename(path))
    if not match:
        raise SystemExit(f"Cannot read the user count from {path} (expected stress-<users>.jtl)")
    return int(match.group(1))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", required=True, help='glob of stress step files, e.g. "results/stress-*.jtl"')
    parser.add_argument("--spike", help="spike test .jtl file")
    parser.add_argument("--p95-limit", type=float, default=200, help="P95 limit in ms")
    parser.add_argument("--max-error-pct", type=float, default=1, help="error rate limit in percent")
    args = parser.parse_args()

    paths = sorted(glob.glob(args.steps), key=users_in)
    if not paths:
        raise SystemExit(f"No files match {args.steps}")
    steps = [(users_in(p), load(p)) for p in paths]

    def within_limits(s):
        return s["p95"] <= args.p95_limit and s["error_pct"] <= args.max_error_pct

    lines = [
        "## Stress test (stepped load)",
        "",
        f"Limits: P95 <= {args.p95_limit:g} ms, errors <= {args.max_error_pct:g}%",
        "",
        "| Users | Samples | Throughput (req/s) | P95 (ms) | P99 (ms) | Max (ms) | Errors | Within limits |",
        "|---:|---:|---:|---:|---:|---:|---:|:---:|",
    ]
    for users, s in steps:
        lines.append(
            f"| {users} | {s['samples']} | {s['throughput']:.1f} | {s['p95']} | {s['p99']} | {s['max']} | "
            f"{s['error_pct']:.1f}% | {'✅' if within_limits(s) else '❌'} |"
        )

    passing = [users for users, s in steps if within_limits(s)]
    capacity = max(passing) if passing else None
    first_break = next((users for users, s in steps if not within_limits(s)), None)

    saturation = None
    for (prev_users, prev), (users, s) in zip(steps, steps[1:]):
        if s["throughput"] < prev["throughput"] * 1.10:
            saturation = (prev_users, users, prev["throughput"], s["throughput"])
            break

    lines.append("")
    if capacity is None:
        lines.append(f"❌ **Capacity:** even the smallest step ({steps[0][0]} users) is outside the limits.")
    elif first_break is None:
        lines.append(f"✅ **Capacity:** all steps are within the limits (tested up to {capacity} users).")
    else:
        lines.append(f"✅ **Capacity:** {capacity} concurrent users; limits are first exceeded at {first_break} users.")
    if saturation:
        prev_users, users, prev_tp, tp = saturation
        lines.append(
            f"⚠️ **Saturation:** going from {prev_users} to {users} users raised throughput only from "
            f"{prev_tp:.1f} to {tp:.1f} req/s; extra users mostly wait in the queue."
        )
    else:
        lines.append("✅ **Saturation:** throughput kept growing at every step (no saturation reached).")

    failures = []
    if steps[0][1]["error_pct"] > args.max_error_pct:
        failures.append(f"errors at {steps[0][0]} users: {steps[0][1]['error_pct']:.1f}%")

    if args.spike:
        spike = load(args.spike)
        lines += [
            "",
            "## Spike test (sudden load)",
            "",
            "| Samples | Throughput (req/s) | P95 (ms) | P99 (ms) | Max (ms) | Errors |",
            "|---:|---:|---:|---:|---:|---:|",
            f"| {spike['samples']} | {spike['throughput']:.1f} | {spike['p95']} | {spike['p99']} | {spike['max']} | "
            f"{spike['error_pct']:.1f}% |",
            "",
        ]
        if spike["error_pct"] > args.max_error_pct:
            failures.append(f"errors during the spike: {spike['error_pct']:.1f}%")
            lines.append(f"❌ **Spike:** {spike['error_pct']:.1f}% of the requests failed.")
        else:
            lines.append("✅ **Spike:** the service absorbed the sudden load without errors above the limit.")

    for failure in failures:
        lines.append(f"\n❌ Gate failed: {failure}")

    report = "\n".join(lines)
    print(report)
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(report + "\n")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
