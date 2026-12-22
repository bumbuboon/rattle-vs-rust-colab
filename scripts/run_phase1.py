#!/usr/bin/env python3
"""Phase 1 reproducible benchmark runner (designed for Colab x86-64 Linux).

Runs:
  1A. Factor-decomposition performance benchmark (6 builds x 5 algorithms x 3 seeds x 7 rounds)
  1B. Assembly & binary-size inspection (objdump -d on hot functions)
  1C. Compile speed & generics monomorphization stress test (clean + incremental)

All results are written under /content/results_phase1/.
"""
import csv
import hashlib
import json
import os
import random
import re
import shutil
import struct
import subprocess
import time
from pathlib import Path
from statistics import median, quantiles

EXP_DIR = Path("/content/exp")
OUT_DIR = Path("/content/results_phase1")
RATTLE_BIN = Path("/opt/rattle/rattle/build/rattle")
RATTLE_LIB = Path("/opt/rattle/rattle/library")
CARGO_BIN = Path.home() / ".cargo" / "bin"

ENV = os.environ.copy()
ENV["PATH"] = f"{CARGO_BIN}:/opt/rattle/rattle/build:/usr/local/bin:{ENV['PATH']}"

NAMES = ["Quick Sort", "Merge Sort", "Binary Search", "BFS", "Dijkstra"]
SEEDS = [42, 2026, 987654321]
ROUNDS = 7

N, M, Q, V, DEG, INF = 500_000, 1_000_000, 250_000, 200_000, 6, 1_000_000_000


def run_cmd(cmd, cwd=None, check=True):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, shell=True, cwd=cwd, env=ENV, capture_output=True, text=True)
    dt = time.perf_counter() - t0
    if check and p.returncode != 0:
        raise RuntimeError(f"Command failed ({p.returncode}): {cmd}\nSTDOUT:\n{p.stdout}\nSTDERR:\n{p.stderr}")
    return p, dt


def rattle_lib_args():
    r = str(RATTLE_LIB)
    return (
        "--library-crates core,os,access,heap,global,alloc,std "
        f"core={r}/core/src/lib.rt "
        f"os={r}/os/src/lib.rt,core "
        f"access={r}/access/src/lib.rt,core,os "
        f"heap={r}/heap/src/lib.rt,core,access,os "
        f"global={r}/global/src/lib.rt,core "
        f"alloc={r}/alloc/src/lib.rt,core,global "
        f"std={r}/std/src/lib.rt,core,access,alloc,global,heap,os"
    )


def reference_sha256(seed: int) -> str:
    """Compute reference SHA-256 identical to doguabaris/Rattle-vs-Rust/run.py."""
    import heapq
    from collections import deque

    state = seed

    def draw():
        nonlocal state
        state = (state * 6364136223846793005 + 1442695040888963407) & ((1 << 64) - 1)
        return state >> 32

    arr = [draw() for _ in range(N)]
    sorted_arr = sorted(arr)

    keys = [draw() % (2 * M) for _ in range(Q)]
    out = [k // 2 if (k & 1) == 0 else M for k in keys]

    edges = [0] * (V * DEG)
    weights = [0] * (V * DEG)
    for e in range(V * DEG):
        edges[e] = (e // DEG + 1) % V if e % DEG == 0 else draw() % V
        weights[e] = 1 + draw() % 100

    dist1 = [INF] * V
    dist1[0] = 0
    dq = deque([0])
    while dq:
        u = dq.popleft()
        nxt = dist1[u] + 1
        base = u * DEG
        for e in range(base, base + DEG):
            v = edges[e]
            if dist1[v] == INF:
                dist1[v] = nxt
                dq.append(v)

    dist2 = [INF] * V
    dist2[0] = 0
    h = [(0, 0)]
    while h:
        d, u = heapq.heappop(h)
        if d != dist2[u]:
            continue
        base = u * DEG
        for e in range(base, base + DEG):
            v = edges[e]
            alt = d + weights[e]
            if alt < dist2[v]:
                dist2[v] = alt
                heapq.heappush(h, (alt, v))

    hsh = hashlib.sha256()
    for seq in (sorted_arr, sorted_arr, out, dist1, dist2):
        hsh.update(struct.pack(f"<{len(seq)}I", *seq))
    return hsh.hexdigest()


def build_phase1_perf(work: Path):
    work.mkdir(parents=True, exist_ok=True)
    src_safe = EXP_DIR / "phase1_perf" / "main_safe.rs"
    src_unsafe = EXP_DIR / "phase1_perf" / "main_unsafe.rs"
    src_native = EXP_DIR / "phase1_perf" / "main_native.rt"
    lib_args = rattle_lib_args()
    threads = max(1, os.cpu_count() or 2)

    builds = [
        ("rust_safe", f"rustc --edition=2024 -C opt-level=3 -C panic=abort '{src_safe}' -o '{work}/rust_safe'"),
        ("rust_safe_avx2", f"rustc --edition=2024 -C opt-level=3 -C panic=abort -C target-cpu=x86-64-v3 '{src_safe}' -o '{work}/rust_safe_avx2'"),
        ("rust_unsafe_avx2", f"rustc --edition=2024 -C opt-level=3 -C panic=abort -C target-cpu=x86-64-v3 '{src_unsafe}' -o '{work}/rust_unsafe_avx2'"),
        ("rust_checked_avx2", f"rustc --edition=2024 -C opt-level=3 -C panic=abort -C overflow-checks=yes -C target-cpu=x86-64-v3 '{src_safe}' -o '{work}/rust_checked_avx2'"),
        ("rattle_native", f"'{RATTLE_BIN}' build -O3 --whole-program --unproved --threads {threads} --crate-name bench --no-debug-assertions bench --output '{work}/rattle_native' {lib_args} bench='{src_native}',core,std && chmod +x '{work}/rattle_native'"),
        ("rattle_checked", f"'{RATTLE_BIN}' build -O3 --whole-program --unproved --threads {threads} --crate-name bench --no-debug-assertions bench --output '{work}/rattle_checked' {lib_args} bench='{src_safe}',core,std && chmod +x '{work}/rattle_checked'"),
    ]

    build_times = {}
    for name, cmd in builds:
        print(f"[Build 1A] {name}...", flush=True)
        _, dt = run_cmd(cmd)
        size = (work / name).stat().st_size
        build_times[name] = {"seconds": round(dt, 4), "binary_bytes": size}
        print(f"  done in {dt:.2f}s ({size:,} bytes)", flush=True)
    return [b[0] for b in builds], build_times


def run_phase1_perf(work: Path, bins: list[str]):
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    print(f"[Run 1A] Pinned to logical CPU {cpu}", flush=True)

    ref_hashes = {s: reference_sha256(s) for s in SEEDS}
    print(f"[Run 1A] Reference hashes: {ref_hashes}", flush=True)

    def exec_one(exe: str, seed: int):
        p = subprocess.run([str(work / exe), str(seed)], capture_output=True, check=True)
        got = hashlib.sha256(p.stdout).hexdigest()
        assert got == ref_hashes[seed], f"Hash mismatch for {exe} seed={seed}: {got} != {ref_hashes[seed]}"
        times_ns = [int(x) for x in p.stderr.decode().split()]
        assert len(times_ns) == 5 and min(times_ns) > 0
        return times_ns

    # Warm-up
    for seed in SEEDS:
        for exe in bins:
            exec_one(exe, seed)
    print("[Run 1A] Warm-up complete (all outputs verified byte-for-byte).", flush=True)

    rng = random.Random(20261222)
    rows = []
    raw_path = OUT_DIR / "phase1_perf_raw.csv"
    with open(raw_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["round", "seed", "position", "binary", "output_sha256"] + [n + "_ns" for n in NAMES])
        for cycle in range(1, ROUNDS + 1):
            for seed in rng.sample(SEEDS, len(SEEDS)):
                for slot, exe in enumerate(rng.sample(bins, len(bins)), 1):
                    ts = exec_one(exe, seed)
                    r = [cycle, seed, slot, exe, ref_hashes[seed]] + ts
                    rows.append(r)
                    w.writerow(r)
            f.flush()
            print(f"[Run 1A] Round {cycle}/{ROUNDS} done", flush=True)

    # Summary CSV
    summary_path = OUT_DIR / "phase1_perf_summary.csv"
    with open(summary_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["test", "binary", "n", "median_ms", "q1_ms", "q3_ms", "min_ms", "max_ms"])
        for i, name in enumerate(NAMES):
            for exe in bins:
                ts = [r[5 + i] / 1e6 for r in rows if r[3] == exe]
                q1, _, q3 = quantiles(ts, n=4, method="inclusive")
                w.writerow([name, exe, len(ts), round(median(ts), 4), round(q1, 4), round(q3, 4), round(min(ts), 4), round(max(ts), 4)])
                print(f"  {name:14s} {exe:18s} median={median(ts):7.3f} ms [{q1:.3f}, {q3:.3f}]", flush=True)

    # Paired bootstrap comparisons
    index = {(r[0], r[1], r[3]): r for r in rows}
    pairs_keys = sorted({(r[0], r[1]) for r in rows})
    comparisons = [
        ("rattle_native", "rust_safe"),
        ("rattle_native", "rust_safe_avx2"),
        ("rattle_native", "rust_unsafe_avx2"),
        ("rust_unsafe_avx2", "rust_safe_avx2"),
        ("rattle_checked", "rust_checked_avx2"),
    ]
    boot_rng = random.Random(177)
    paired_path = OUT_DIR / "phase1_perf_paired.csv"
    with open(paired_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["test", "bin_a", "bin_b", "a_wins", "b_wins", "median_ratio_a_over_b", "ci95_low", "ci95_high"])
        for a, b in comparisons:
            for i, name in enumerate(NAMES):
                ratios = [index[(rd, sd, a)][5 + i] / index[(rd, sd, b)][5 + i] for rd, sd in pairs_keys]
                boots = sorted(median(boot_rng.choices(ratios, k=len(ratios))) for _ in range(10000))
                w.writerow([
                    name, a, b,
                    sum(v < 1 for v in ratios),
                    sum(v > 1 for v in ratios),
                    round(median(ratios), 4),
                    round(boots[249], 4),
                    round(boots[9749], 4),
                ])


def analyze_asm(work: Path, bins: list[str]):
    """Disassemble binaries and collect instruction & branch statistics for the 5 benchmark functions."""
    print("[Run 1B] Analyzing disassembly with objdump...", flush=True)
    target_funcs = ["quick", "merge", "search", "bfs", "dijkstra"]
    asm_stats = {}
    for exe in bins:
        p, _ = run_cmd(f"objdump -d -C '{work}/{exe}'")
        lines = p.stdout.splitlines()
        func_blocks = {}
        cur_name = None
        cur_insns = []

        def flush_func():
            if cur_name and cur_insns:
                for tf in target_funcs:
                    # Match exact bench::func or ::func<...> or main_safe::func
                    if re.search(rf"(^|::|_){tf}(::|h[0-9a-f]+)?$", cur_name) or cur_name == tf or f"::{tf}" in cur_name:
                        # Exclude std/core library functions
                        if any(skip in cur_name for skip in ("core::", "alloc::", "std::", "__", "panic", "slice::")):
                            continue
                        # Keep the largest block if multiple fragments exist
                        if tf not in func_blocks or len(cur_insns) > len(func_blocks[tf]["insns"]):
                            func_blocks[tf] = {"symbol": cur_name, "insns": list(cur_insns)}

        hdr_re = re.compile(r"^[0-9a-f]+\s+<(.+)>:$")
        insn_re = re.compile(r"^\s+[0-9a-f]+:\s+(?:[0-9a-f]{2}\s+)+\s*(.+)$")
        for line in lines:
            m = hdr_re.match(line)
            if m:
                flush_func()
                cur_name = m.group(1)
                cur_insns = []
                continue
            if cur_name:
                im = insn_re.match(line)
                if im:
                    cur_insns.append(im.group(1).strip())
        flush_func()

        # Also record .text section size
        sz_p, _ = run_cmd(f"size '{work}/{exe}'")
        text_size = None
        sz_lines = sz_p.stdout.strip().splitlines()
        if len(sz_lines) >= 2:
            text_size = int(sz_lines[1].split()[0])

        exe_info = {"binary_bytes": (work / exe).stat().st_size, "text_bytes": text_size, "functions": {}}
        for tf in target_funcs:
            if tf in func_blocks:
                insns = func_blocks[tf]["insns"]
                cond_jumps = sum(1 for x in insns if re.match(r"^j(?!mp\b)[a-z]+", x))
                ud2_or_trap = sum(1 for x in insns if re.match(r"^(ud2|int3)\b", x))
                panic_calls = sum(1 for x in insns if "panic" in x or "bounds" in x or "abort" in x)
                exe_info["functions"][tf] = {
                    "symbol": func_blocks[tf]["symbol"],
                    "total_insns": len(insns),
                    "cond_jumps": cond_jumps,
                    "ud2_or_trap": ud2_or_trap,
                    "panic_or_bounds_calls": panic_calls,
                }
            else:
                exe_info["functions"][tf] = {"note": "inlined_or_not_found"}
        asm_stats[exe] = exe_info
    (OUT_DIR / "phase1_asm_stats.json").write_text(json.dumps(asm_stats, indent=2))
    print("[Run 1B] Saved phase1_asm_stats.json", flush=True)


def run_build_speed(work: Path):
    """Measure clean & incremental build times on main_safe and generics-heavy workloads."""
    print("[Run 1C] Running compile speed & generics monomorphization tests...", flush=True)
    bdir = work / "build_bench"
    if bdir.exists():
        shutil.rmtree(bdir)
    bdir.mkdir(parents=True)

    gen_script = EXP_DIR / "phase1_build" / "gen_generics.py"
    lib_args = rattle_lib_args()
    threads = max(1, os.cpu_count() or 2)

    results = {"threads": threads, "workloads": {}}

    # Pre-compile Rattle stdlib interfaces once with Bazel? No, we also test direct rattle build
    # and Bazel incremental in Phase 2. Here we measure direct single-command rustc vs rattle --unproved,
    # AND Cargo incremental project builds (clean vs 1-line edit).
    for label, num_types, num_fns in [("generics_medium_24x12", 24, 12), ("generics_heavy_48x16", 48, 16)]:
        wdir = bdir / label
        wdir.mkdir(parents=True)
        rs_v0 = wdir / "main_v0.rs"
        rs_v1 = wdir / "main_v1.rs"
        rt_v0 = wdir / "main_v0.rt"
        rt_v1 = wdir / "main_v1.rt"

        run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rust --tweak 0 --out '{rs_v0}'")
        run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rust --tweak 1 --out '{rs_v1}'")
        run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rattle_native --tweak 0 --out '{rt_v0}'")
        run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rattle_native --tweak 1 --out '{rt_v1}'")

        wres = {
            "num_types": num_types,
            "num_fns": num_fns,
            "instantiations": num_types * num_fns,
            "source_lines": len(rs_v0.read_text().splitlines()),
            "timings": {},
        }

        # 1. Cargo clean + incremental (debug & release)
        cargo_proj = wdir / "cargo_proj"
        (cargo_proj / "src").mkdir(parents=True)
        (cargo_proj / "Cargo.toml").write_text(
            '[package]\nname = "genbench"\nversion = "0.1.0"\nedition = "2024"\n'
        )
        for profile, flag, out_sub in [("cargo_debug", "", "debug/genbench"), ("cargo_release", "--release", "release/genbench")]:
            shutil.rmtree(cargo_proj / "target", ignore_errors=True)
            shutil.copy(rs_v0, cargo_proj / "src" / "main.rs")
            _, dt_clean = run_cmd(f"cargo build {flag}", cwd=cargo_proj)
            out_bin = cargo_proj / "target" / out_sub
            # Verify execution output
            p_out, _ = run_cmd(f"'{out_bin}'")
            shutil.copy(rs_v1, cargo_proj / "src" / "main.rs")
            _, dt_inc = run_cmd(f"cargo build {flag}", cwd=cargo_proj)
            wres["timings"][profile] = {
                "clean_s": round(dt_clean, 4),
                "incremental_1line_s": round(dt_inc, 4),
                "binary_bytes": out_bin.stat().st_size,
                "stdout_v0": p_out.stdout.strip(),
            }
            print(f"  [{label}] {profile:18s} clean={dt_clean:.3f}s inc={dt_inc:.3f}s size={out_bin.stat().st_size:,}", flush=True)

        # 2. Direct rustc -O0 and -O3
        for opt_name, opt_flag in [("rustc_O0", "-C opt-level=0"), ("rustc_O3", "-C opt-level=3")]:
            out_bin = wdir / opt_name
            _, dt = run_cmd(f"rustc --edition=2024 {opt_flag} -C panic=abort '{rs_v0}' -o '{out_bin}'")
            p_out, _ = run_cmd(f"'{out_bin}'")
            wres["timings"][opt_name] = {
                "clean_s": round(dt, 4),
                "binary_bytes": out_bin.stat().st_size,
                "stdout_v0": p_out.stdout.strip(),
            }
            print(f"  [{label}] {opt_name:18s} clean={dt:.3f}s size={out_bin.stat().st_size:,}", flush=True)

        # 3. Direct rattle build --unproved (baseline -O0ish vs -O3, full from-source libs)
        for rname, rflag in [("rattle_unproved_dev", ""), ("rattle_unproved_O3", "-O3 --whole-program")]:
            out_bin = wdir / rname
            _, dt = run_cmd(
                f"'{RATTLE_BIN}' build {rflag} --unproved --threads {threads} --crate-name genbench "
                f"--output '{out_bin}' {lib_args} genbench='{rt_v0}',core,std && chmod +x '{out_bin}'"
            )
            p_out, _ = run_cmd(f"'{out_bin}'")
            wres["timings"][rname] = {
                "clean_with_stdlib_s": round(dt, 4),
                "binary_bytes": out_bin.stat().st_size,
                "stdout_v0": p_out.stdout.strip(),
            }
            print(f"  [{label}] {rname:18s} clean_with_stdlib={dt:.3f}s size={out_bin.stat().st_size:,}", flush=True)

        # 4. Rattle incremental via prebuilt stdlib (.rti) if available via bazel --output_groups=code
        results["workloads"][label] = wres

    # Also measure Rattle --unproved incremental with prebuilt library .rti via Bazel --output_groups=code
    print("[Run 1C] Building Rattle stdlib --output_groups=code via Bazel to measure crate-only Rattle build speed...", flush=True)
    bazel_jobs = max(1, os.cpu_count() or 2)
    _, dt_lib = run_cmd(
        f"bazel --batch build --jobs={bazel_jobs} --output_groups=code //library/{{core,os,access,heap,global,alloc,std}}",
        cwd="/opt/rattle/rattle",
    )
    results["bazel_stdlib_code_build_s"] = round(dt_lib, 4)
    print(f"  Bazel stdlib code built in {dt_lib:.2f}s", flush=True)

    rti_args = (
        "--library-crates core,os,access,heap,global,alloc,std "
        + " ".join(
            f"{c}=/opt/rattle/rattle/bazel-bin/library/{c}/{c}.rti"
            for c in ["core", "os", "access", "heap", "global", "alloc", "std"]
        )
    )
    for label in results["workloads"]:
        wdir = bdir / label
        rt_v0 = wdir / "main_v0.rt"
        for rname, rflag in [("rattle_unproved_dev_cached_std", ""), ("rattle_unproved_O3_cached_std", "-O3")]:
            out_bin = wdir / rname
            # Warm once then time 3 runs
            times = []
            for _ in range(3):
                _, dt = run_cmd(
                    f"'{RATTLE_BIN}' build {rflag} --unproved --threads {threads} --crate-name genbench "
                    f"--output '{out_bin}' {rti_args} genbench='{rt_v0}',core,std && chmod +x '{out_bin}'"
                )
                times.append(dt)
            p_out, _ = run_cmd(f"'{out_bin}'")
            results["workloads"][label]["timings"][rname] = {
                "median_s": round(median(times), 4),
                "runs_s": [round(t, 4) for t in times],
                "binary_bytes": out_bin.stat().st_size,
                "stdout_v0": p_out.stdout.strip(),
            }
            print(f"  [{label}] {rname:30s} median={median(times):.3f}s size={out_bin.stat().st_size:,}", flush=True)

    (OUT_DIR / "phase1_build_speed.json").write_text(json.dumps(results, indent=2))
    print("[Run 1C] Saved phase1_build_speed.json", flush=True)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    work = Path("/content/work_phase1")
    bins, build_times = build_phase1_perf(work)
    (OUT_DIR / "phase1_perf_build_times.json").write_text(json.dumps(build_times, indent=2))
    run_phase1_perf(work, bins)
    analyze_asm(work, bins)
    print("\n=== Phase 1A & 1B COMPLETE ===", flush=True)


if __name__ == "__main__":
    main()
