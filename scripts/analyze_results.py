#!/usr/bin/env python3
"""Reproducible statistical analysis script over collected Phase 1 & Phase 2 raw data."""
import csv
import json
import random
from pathlib import Path
from statistics import median, quantiles

RES = Path(__file__).resolve().parent.parent / "results"


def print_phase1_summary():
    raw_path = RES / "phase1_perf_raw.csv"
    if not raw_path.exists():
        print("phase1_perf_raw.csv not found")
        return
    rows = list(csv.DictReader(raw_path.open()))
    tests = ["Quick Sort", "Merge Sort", "Binary Search", "BFS", "Dijkstra"]
    bins = sorted({r["binary"] for r in rows})
    print("=== Phase 1 Performance Medians (ms) ===")
    for t in tests:
        col = f"{t}_ns"
        parts = []
        for b in bins:
            vals = [int(r[col]) / 1e6 for r in rows if r["binary"] == b]
            q1, _, q3 = quantiles(vals, n=4, method="inclusive")
            parts.append(f"{b}={median(vals):.2f}[{q1:.2f},{q3:.2f}]")
        print(f"  {t:14s}: " + " | ".join(parts))

    paired_path = RES / "phase1_perf_paired.csv"
    if paired_path.exists():
        print("\n=== Phase 1 Paired Bootstrap Ratios (bin_a / bin_b; <1 favors bin_a) ===")
        for r in csv.DictReader(paired_path.open()):
            print(
                f"  {r['test']:14s} {r['bin_a']:16s} / {r['bin_b']:18s} "
                f"ratio={float(r['median_ratio_a_over_b']):.4f} "
                f"95%CI=[{float(r['ci95_low']):.4f}, {float(r['ci95_high']):.4f}] "
                f"wins={r['a_wins']}:{r['b_wins']}"
            )


def print_json_summary(filename: str, title: str):
    p = RES / filename
    if not p.exists():
        return
    print(f"\n=== {title} ({filename}) ===")
    print(json.dumps(json.loads(p.read_text()), indent=2))


def main():
    print_phase1_summary()
    print_json_summary("phase1_asm_stats.json", "Phase 1 Assembly Stats")
    print_json_summary("phase1_build_speed.json", "Phase 1 Build Speed")
    print_json_summary("phase2_summary.json", "Phase 2 Summary (Proved Bench + Bug Detection)")
    print_json_summary("phase2_proved_bench.json", "Phase 2 Proved Benchmark (Raw JSON)")
    print_json_summary("phase2_bugs_report.json", "Phase 2 Bug Detection Matrix (Raw JSON)")


if __name__ == "__main__":
    main()
