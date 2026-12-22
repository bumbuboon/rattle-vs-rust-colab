#!/usr/bin/env python3
"""Phase 2 reproducible runner (Colab x86-64 Linux, //library/core proved cache warm).

Runs:
  2A. End-to-end PROVED O3 Binary Search benchmark (rattle_proved vs rattle_unproved vs rust_safe_avx2 vs rust_unsafe_avx2)
      + proved build time (first + 1-line edit incremental) + exact objdump disassembly of `binary_search_one`.
  2B. Bug-injection static detection suite (6 bug classes B1..B6 + 6 positive controls):
      rustc vs cargo clippy -D warnings vs Rattle (proved Bazel build).
"""
import csv
import json
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path
from statistics import median, quantiles

EXP_DIR = Path("/content/exp")
RATTLE_ROOT = Path("/opt/rattle/rattle")
RATTLE_BIN = RATTLE_ROOT / "build" / "rattle"
OUT_DIR = Path("/content/results_phase2")
CARGO_BIN = Path.home() / ".cargo" / "bin"

ENV = os.environ.copy()
ENV["PATH"] = f"{CARGO_BIN}:/opt/rattle/rattle/build:/usr/local/bin:{ENV['PATH']}"


def run_cmd(cmd, cwd=None, check=False):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, shell=True, cwd=cwd, env=ENV, capture_output=True, text=True)
    dt = time.perf_counter() - t0
    if check and p.returncode != 0:
        raise RuntimeError(f"Command failed ({p.returncode}): {cmd}\nSTDOUT:\n{p.stdout[-2000:]}\nSTDERR:\n{p.stderr[-2000:]}")
    return p, dt


def extract_disasm_func(bin_path: Path, func_substr: str):
    p, _ = run_cmd(f"objdump -d -C '{bin_path}'", check=True)
    hdr_re = re.compile(r"^[0-9a-f]+\s+<(.+)>:$")
    insn_re = re.compile(r"^\s+[0-9a-f]+:\s+(?:[0-9a-f]{2}\s+)+\s*(.+)$")
    cur_name = None
    cur_insns = []
    best = None

    def flush():
        nonlocal best
        if cur_name and cur_insns and func_substr in cur_name:
            if not any(s in cur_name for s in ("core::", "std::", "alloc::")):
                if best is None or len(cur_insns) > len(best["insns"]):
                    best = {"symbol": cur_name, "insns": list(cur_insns)}

    for line in p.stdout.splitlines():
        m = hdr_re.match(line)
        if m:
            flush()
            cur_name = m.group(1)
            cur_insns = []
            continue
        if cur_name:
            im = insn_re.match(line)
            if im:
                cur_insns.append(im.group(1).strip())
    flush()

    if best is None:
        return {"found": False}
    insns = best["insns"]
    return {
        "found": True,
        "symbol": best["symbol"],
        "total_insns": len(insns),
        "cond_jumps": sum(1 for x in insns if re.match(r"^j(?!mp\b)[a-z]+", x)),
        "cmov_insns": sum(1 for x in insns if x.startswith("cmov")),
        "ud2_or_trap": sum(1 for x in insns if re.match(r"^(ud2|int3)\b", x)),
        "panic_or_bounds_calls": sum(1 for x in insns if "panic" in x or "bounds" in x or "abort" in x),
        "disassembly": insns,
    }


def run_phase2a_proved_bench():
    print("\n================ Phase 2A: Proved O3 Binary Search ================", flush=True)
    dst = RATTLE_ROOT / "exp_proved_bench"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(EXP_DIR / "phase2_proved_bench", dst)

    threads = max(1, os.cpu_count() or 2)
    report = {"build": {}, "benchmark": {}, "disassembly": {}}

    # 1. Build PROVED O3 binary via Bazel
    print("[2A] Building //exp_proved_bench:proved_bsearch (PROVED, o3=True)...", flush=True)
    p_pro, dt_pro = run_cmd(f"bazel build --jobs={threads} //exp_proved_bench:proved_bsearch", cwd=RATTLE_ROOT)
    report["build"]["rattle_proved_clean"] = {
        "returncode": p_pro.returncode,
        "seconds": round(dt_pro, 4),
        "stderr_tail": p_pro.stderr[-2500:],
    }
    print(f"  rattle_proved clean rc={p_pro.returncode} in {dt_pro:.2f}s", flush=True)
    if p_pro.returncode != 0:
        print(p_pro.stderr[-2500:], flush=True)
        (OUT_DIR / "phase2_proved_bench.json").write_text(json.dumps(report, indent=2))
        return report

    proved_bin = RATTLE_ROOT / "bazel-bin" / "exp_proved_bench" / "proved_bsearch"
    verdict_files = list((RATTLE_ROOT / "bazel-bin" / "exp_proved_bench").glob("*verdict*"))
    report["build"]["rattle_proved_clean"]["binary_bytes"] = proved_bin.stat().st_size
    report["build"]["rattle_proved_clean"]["verdict_files"] = [f.name for f in verdict_files]

    # Measure 1-line incremental proved build (changing seed 42 -> 43 and back)
    main_rt = dst / "src" / "main.rt"
    orig_src = main_rt.read_text()
    main_rt.write_text(orig_src.replace("let mut state: u64 = 42;", "let mut state: u64 = 43;"))
    p_inc, dt_inc = run_cmd(f"bazel build --jobs={threads} //exp_proved_bench:proved_bsearch", cwd=RATTLE_ROOT)
    report["build"]["rattle_proved_incremental_1line"] = {
        "returncode": p_inc.returncode,
        "seconds": round(dt_inc, 4),
    }
    print(f"  rattle_proved 1-line incremental rc={p_inc.returncode} in {dt_inc:.2f}s", flush=True)
    # Restore seed=42 and rebuild for benchmarking
    main_rt.write_text(orig_src)
    run_cmd(f"bazel build --jobs={threads} //exp_proved_bench:proved_bsearch", cwd=RATTLE_ROOT, check=True)

    # Copy proved binary out so Bazel sandbox paths don't interfere
    work = Path("/content/work_phase2a")
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(proved_bin, work / "rattle_proved")
    os.chmod(work / "rattle_proved", 0o755)

    # 2. Build comparison binaries on the exact same workload
    src_safe = dst / "bench_safe.rs"
    src_unsafe = dst / "bench_unsafe.rs"
    core_rt = RATTLE_ROOT / "library" / "core" / "src" / "lib.rt"

    other_builds = [
        ("rust_safe_avx2", f"rustc --edition=2024 -C opt-level=3 -C panic=abort -C target-cpu=x86-64-v3 '{src_safe}' -o '{work}/rust_safe_avx2'"),
        ("rust_unsafe_avx2", f"rustc --edition=2024 -C opt-level=3 -C panic=abort -C target-cpu=x86-64-v3 '{src_unsafe}' -o '{work}/rust_unsafe_avx2'"),
        ("rattle_unproved", f"'{RATTLE_BIN}' build -O3 --whole-program --unproved --threads {threads} --crate-name proved_bsearch --no-debug-assertions proved_bsearch --output '{work}/rattle_unproved' --library-crates core core='{core_rt}' proved_bsearch='{main_rt}',core && chmod +x '{work}/rattle_unproved'"),
    ]
    for name, cmd in other_builds:
        _, dt = run_cmd(cmd, check=True)
        sz = (work / name).stat().st_size
        report["build"][name] = {"seconds": round(dt, 4), "binary_bytes": sz}
        print(f"  {name:18s} built in {dt:.2f}s ({sz:,} bytes)", flush=True)

    # 3. Verify identical exit code checksum across all 4 binaries + benchmark 21 rounds
    bins = ["rust_safe_avx2", "rust_unsafe_avx2", "rattle_unproved", "rattle_proved"]
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})

    exit_codes = {}
    for b in bins:
        p = subprocess.run([str(work / b)])
        exit_codes[b] = p.returncode
    print(f"  Checksum exit codes: {exit_codes}", flush=True)
    assert len(set(exit_codes.values())) == 1, f"Exit code mismatch: {exit_codes}"
    report["benchmark"]["checksum_exit_code"] = exit_codes[bins[0]]
    report["benchmark"]["pinned_cpu"] = cpu

    # Warm-up 2 runs each
    for _ in range(2):
        for b in bins:
            subprocess.run([str(work / b)])

    rng = random.Random(20261222)
    rounds = 21
    raw_rows = []
    for rd in range(1, rounds + 1):
        for pos, b in enumerate(rng.sample(bins, len(bins)), 1):
            t0 = time.perf_counter_ns()
            p = subprocess.run([str(work / b)])
            dt_ns = time.perf_counter_ns() - t0
            assert p.returncode == exit_codes[bins[0]]
            raw_rows.append({"round": rd, "position": pos, "binary": b, "time_ns": dt_ns})

    # Save raw CSV
    with open(OUT_DIR / "phase2a_proved_bench_raw.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["round", "position", "binary", "time_ns"])
        w.writeheader()
        w.writerows(raw_rows)

    # Summarize
    summary = {}
    for b in bins:
        ts = [r["time_ns"] / 1e6 for r in raw_rows if r["binary"] == b]
        q1, _, q3 = quantiles(ts, n=4, method="inclusive")
        summary[b] = {
            "n": len(ts),
            "median_ms": round(median(ts), 4),
            "q1_ms": round(q1, 4),
            "q3_ms": round(q3, 4),
            "min_ms": round(min(ts), 4),
            "max_ms": round(max(ts), 4),
        }
        print(f"  [2A] {b:18s} median={median(ts):7.3f} ms [{q1:.3f}, {q3:.3f}]", flush=True)
    report["benchmark"]["summary"] = summary

    # Paired ratios
    idx = {(r["round"], r["binary"]): r["time_ns"] for r in raw_rows}
    boot_rng = random.Random(177)
    paired = []
    for a, b in [
        ("rattle_proved", "rattle_unproved"),
        ("rattle_proved", "rust_safe_avx2"),
        ("rattle_proved", "rust_unsafe_avx2"),
        ("rust_unsafe_avx2", "rust_safe_avx2"),
    ]:
        ratios = [idx[(rd, a)] / idx[(rd, b)] for rd in range(1, rounds + 1)]
        boots = sorted(median(boot_rng.choices(ratios, k=len(ratios))) for _ in range(10000))
        entry = {
            "bin_a": a,
            "bin_b": b,
            "a_wins": sum(v < 1 for v in ratios),
            "b_wins": sum(v > 1 for v in ratios),
            "median_ratio_a_over_b": round(median(ratios), 4),
            "ci95_low": round(boots[249], 4),
            "ci95_high": round(boots[9749], 4),
        }
        paired.append(entry)
        print(f"  [2A pair] {a} / {b} = {entry['median_ratio_a_over_b']:.4f} [{entry['ci95_low']:.4f}, {entry['ci95_high']:.4f}] ({entry['a_wins']}:{entry['b_wins']})", flush=True)
    report["benchmark"]["paired"] = paired

    # Disassembly of binary_search_one in all 4 binaries
    for b in bins:
        info = extract_disasm_func(work / b, "binary_search_one")
        report["disassembly"][b] = info
        if info.get("found"):
            print(f"  [2A asm] {b:18s} insns={info['total_insns']} jcc={info['cond_jumps']} cmov={info['cmov_insns']} trap={info['ud2_or_trap']} panic_calls={info['panic_or_bounds_calls']}", flush=True)

    # Line counts of source vs proof
    report["proof_effort"] = {
        "main_rt_lines": len(orig_src.splitlines()),
        "invariants_antt_lines": len((dst / "proofs" / "Invariants.antt").read_text().splitlines()),
        "lib_antt_lines": len((dst / "proofs" / "Lib.antt").read_text().splitlines()),
    }

    (OUT_DIR / "phase2_proved_bench.json").write_text(json.dumps(report, indent=2))
    return report


def run_phase2b_bugs():
    print("\n================ Phase 2B: Bug-Injection Detection Suite ================", flush=True)
    dst = RATTLE_ROOT / "exp_bugs"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(EXP_DIR / "phase2_bugs", dst)

    threads = max(1, os.cpu_count() or 2)
    cases = [
        ("b1_unsafe_oob", "b1_bug", "b1_fixed", "unsafe raw pointer out-of-bounds read (UB)"),
        ("b2_overflow_midpoint", "b2_bug", "b2_fixed", "classic binary-search midpoint overflow (lo + hi) / 2"),
        ("b3_spec_off_by_one", "b3_bug", "b3_fixed", "functional specification off-by-one bug"),
        ("b4_unlawful_ord", "b4_bug", "b4_fixed", "unlawful Ord impl violating reflexivity/antisymmetry"),
        ("b5_nontermination", "b5_bug", "b5_fixed", "binary-search infinite loop (lo = mid)"),
        ("b6_linear_leak", "b6_bug", "b6_fixed", "linear resource handle dropped on early return"),
    ]

    clippy_work = Path("/content/work_clippy")
    results = []

    for folder, bug_target, fixed_target, desc in cases:
        print(f"\n--- {folder}: {desc} ---", flush=True)
        cdir = dst / folder
        bug_rs = cdir / "bug.rs"

        # 1. rustc -O3
        p_rustc, dt_rustc = run_cmd(f"rustc --edition=2024 -C opt-level=3 '{bug_rs}' -o '/tmp/{folder}_rs'")
        # 2. cargo clippy -- -D warnings
        if clippy_work.exists():
            shutil.rmtree(clippy_work)
        (clippy_work / "src").mkdir(parents=True)
        (clippy_work / "Cargo.toml").write_text(f'[package]\nname = "{folder}"\nversion = "0.1.0"\nedition = "2024"\n')
        shutil.copy(bug_rs, clippy_work / "src" / "main.rs")
        p_clippy, dt_clippy = run_cmd("cargo clippy -- -D warnings", cwd=clippy_work)

        # 3. Rattle proved build on buggy code (expect REJECTED / rc != 0)
        p_rt_bug, dt_rt_bug = run_cmd(
            f"bazel build --jobs={threads} //exp_bugs/{folder}/rattle_bug:{bug_target}",
            cwd=RATTLE_ROOT,
        )
        # 4. Rattle proved build on fixed positive control (expect PROVED / rc == 0)
        p_rt_fix, dt_rt_fix = run_cmd(
            f"bazel build --jobs={threads} //exp_bugs/{folder}/rattle_fixed:{fixed_target}",
            cwd=RATTLE_ROOT,
        )
        fixed_exit = None
        if p_rt_fix.returncode == 0:
            fx_bin = RATTLE_ROOT / "bazel-bin" / "exp_bugs" / folder / "rattle_fixed" / fixed_target
            fixed_exit = subprocess.run([str(fx_bin)]).returncode

        entry = {
            "id": folder,
            "description": desc,
            "rustc_O3": {
                "accepted": p_rustc.returncode == 0,
                "detected_bug": p_rustc.returncode != 0,
                "seconds": round(dt_rustc, 3),
                "stderr_excerpt": p_rustc.stderr[-600:],
            },
            "cargo_clippy_deny_warnings": {
                "accepted": p_clippy.returncode == 0,
                "detected_bug": p_clippy.returncode != 0,
                "seconds": round(dt_clippy, 3),
                "stderr_excerpt": p_clippy.stderr[-600:],
            },
            "rattle_proved_bug": {
                "returncode": p_rt_bug.returncode,
                "detected_bug": p_rt_bug.returncode != 0,
                "seconds": round(dt_rt_bug, 3),
                "error_excerpt": (p_rt_bug.stdout + "\n" + p_rt_bug.stderr)[-1800:],
            },
            "rattle_proved_fixed_control": {
                "returncode": p_rt_fix.returncode,
                "proved": p_rt_fix.returncode == 0,
                "seconds": round(dt_rt_fix, 3),
                "run_exit_code": fixed_exit,
                "error_excerpt": "" if p_rt_fix.returncode == 0 else (p_rt_fix.stdout + "\n" + p_rt_fix.stderr)[-1800:],
            },
        }
        results.append(entry)
        print(
            f"  rustc_detected={entry['rustc_O3']['detected_bug']} | "
            f"clippy_detected={entry['cargo_clippy_deny_warnings']['detected_bug']} | "
            f"rattle_bug_detected={entry['rattle_proved_bug']['detected_bug']} ({dt_rt_bug:.1f}s) | "
            f"rattle_fixed_proved={entry['rattle_proved_fixed_control']['proved']} ({dt_rt_fix:.1f}s, exit={fixed_exit})",
            flush=True,
        )

    (OUT_DIR / "phase2_bugs_report.json").write_text(json.dumps(results, indent=2))
    return results


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    run_phase2a_proved_bench()
    run_phase2b_bugs()
    print("\n=== Phase 2 ALL COMPLETE ===", flush=True)


if __name__ == "__main__":
    main()
