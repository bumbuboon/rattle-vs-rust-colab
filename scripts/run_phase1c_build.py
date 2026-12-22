#!/usr/bin/env python3
"""Phase 1C: Compile speed & generics monomorphization benchmark (clean + incremental + cached stdlib)."""
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from statistics import median

EXP_DIR = Path("/content/exp")
OUT_DIR = Path("/content/results_phase1")
RATTLE_BIN = Path("/opt/rattle/rattle/build/rattle")
RATTLE_LIB = Path("/opt/rattle/rattle/library")
CARGO_BIN = Path.home() / ".cargo" / "bin"

ENV = os.environ.copy()
ENV["PATH"] = f"{CARGO_BIN}:/opt/rattle/rattle/build:/usr/local/bin:{ENV['PATH']}"


def run_cmd(cmd, cwd=None, check=True):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, shell=True, cwd=cwd, env=ENV, capture_output=True, text=True)
    dt = time.perf_counter() - t0
    if check and p.returncode != 0:
        raise RuntimeError(f"Command failed ({p.returncode}): {cmd}\nSTDOUT:\n{p.stdout[-1500:]}\nSTDERR:\n{p.stderr[-1500:]}")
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


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bdir = Path("/content/work_phase1/build_bench")
    if bdir.exists():
        shutil.rmtree(bdir)
    bdir.mkdir(parents=True)

    gen_script = EXP_DIR / "phase1_build" / "gen_generics.py"
    lib_args = rattle_lib_args()
    threads = max(1, os.cpu_count() or 2)

    results = {"threads": threads, "workloads": {}}

    # 1. Pre-build Rattle stdlib --output_groups=code via Bazel so we can measure crate-only Rattle builds
    print("[1C] Building Rattle stdlib --output_groups=code via Bazel...", flush=True)
    _, dt_lib = run_cmd(
        f"bazel --batch build --jobs={threads} --output_groups=code "
        "//library/core //library/os //library/access //library/heap //library/global //library/alloc //library/std",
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

    workloads = [
        ("bench_5algos", None, None),
        ("generics_24x12", 24, 12),
        ("generics_48x16", 48, 16),
        ("generics_96x20", 96, 20),
    ]

    for label, num_types, num_fns in workloads:
        wdir = bdir / label
        wdir.mkdir(parents=True)
        rs_v0 = wdir / "main_v0.rs"
        rs_v1 = wdir / "main_v1.rs"
        rt_v0 = wdir / "main_v0.rt"
        rt_v1 = wdir / "main_v1.rt"

        if num_types is None:
            shutil.copy(EXP_DIR / "phase1_perf" / "main_safe.rs", rs_v0)
            rs_v1.write_text(rs_v0.read_text().replace("const INF: usize = 1_000_000_000;", "const INF: usize = 1_000_000_001;"))
            shutil.copy(EXP_DIR / "phase1_perf" / "main_native.rt", rt_v0)
            rt_v1.write_text(rt_v0.read_text().replace("const INF: usize = 1_000_000_000;", "const INF: usize = 1_000_000_001;"))
            inst = 0
        else:
            run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rust --tweak 0 --out '{rs_v0}'")
            run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rust --tweak 1 --out '{rs_v1}'")
            run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rattle_native --tweak 0 --out '{rt_v0}'")
            run_cmd(f"python3 '{gen_script}' --types {num_types} --fns {num_fns} --dialect rattle_native --tweak 1 --out '{rt_v1}'")
            inst = num_types * num_fns

        wres = {
            "num_types": num_types,
            "num_fns": num_fns,
            "instantiations": inst,
            "source_lines": len(rs_v0.read_text().splitlines()),
            "timings": {},
        }

        # Cargo debug & release (clean + 1-line incremental)
        cargo_proj = wdir / "cargo_proj"
        (cargo_proj / "src").mkdir(parents=True)
        (cargo_proj / "Cargo.toml").write_text('[package]\nname = "genbench"\nversion = "0.1.0"\nedition = "2024"\n')
        for profile, flag, out_sub in [("cargo_debug", "", "debug/genbench"), ("cargo_release", "--release", "release/genbench")]:
            shutil.rmtree(cargo_proj / "target", ignore_errors=True)
            shutil.copy(rs_v0, cargo_proj / "src" / "main.rs")
            _, dt_clean = run_cmd(f"cargo build {flag}", cwd=cargo_proj)
            out_bin = cargo_proj / "target" / out_sub
            shutil.copy(rs_v1, cargo_proj / "src" / "main.rs")
            _, dt_inc = run_cmd(f"cargo build {flag}", cwd=cargo_proj)
            wres["timings"][profile] = {
                "clean_s": round(dt_clean, 4),
                "incremental_1line_s": round(dt_inc, 4),
                "binary_bytes": out_bin.stat().st_size,
            }
            print(f"  [{label:16s}] {profile:28s} clean={dt_clean:.3f}s inc={dt_inc:.3f}s size={out_bin.stat().st_size:,}", flush=True)

        # Direct rustc -O0 / -O3 (3 runs median)
        for opt_name, opt_flag in [("rustc_O0", "-C opt-level=0"), ("rustc_O3", "-C opt-level=3")]:
            out_bin = wdir / opt_name
            runs = []
            for _ in range(3):
                _, dt = run_cmd(f"rustc --edition=2024 {opt_flag} -C panic=abort '{rs_v0}' -o '{out_bin}'")
                runs.append(dt)
            wres["timings"][opt_name] = {
                "median_s": round(median(runs), 4),
                "runs_s": [round(t, 4) for t in runs],
                "binary_bytes": out_bin.stat().st_size,
            }
            print(f"  [{label:16s}] {opt_name:28s} median={median(runs):.3f}s size={out_bin.stat().st_size:,}", flush=True)

        # Rattle --unproved with prebuilt stdlib .rti (fair crate-only comparison vs rustc!)
        for rname, rflag in [("rattle_unproved_dev_cached", ""), ("rattle_unproved_O3_cached", "-O3")]:
            out_bin = wdir / rname
            runs = []
            for _ in range(3):
                _, dt = run_cmd(
                    f"'{RATTLE_BIN}' build {rflag} --unproved --threads {threads} --crate-name genbench "
                    f"--output '{out_bin}' {rti_args} genbench='{rt_v0}',core,std && chmod +x '{out_bin}'"
                )
                runs.append(dt)
            # Also verify output matches rustc_O0 for generics workloads
            stdout_check = None
            if num_types is not None:
                p_rs, _ = run_cmd(f"'{wdir}/rustc_O0'")
                p_rt, _ = run_cmd(f"'{out_bin}'")
                assert p_rs.stdout.strip() == p_rt.stdout.strip(), f"Output mismatch: {p_rs.stdout} vs {p_rt.stdout}"
                stdout_check = p_rt.stdout.strip()
            wres["timings"][rname] = {
                "median_s": round(median(runs), 4),
                "runs_s": [round(t, 4) for t in runs],
                "binary_bytes": out_bin.stat().st_size,
                "verified_stdout": stdout_check,
            }
            print(f"  [{label:16s}] {rname:28s} median={median(runs):.3f}s size={out_bin.stat().st_size:,}", flush=True)

        # Rattle --unproved full from-source stdlib (cold)
        out_bin = wdir / "rattle_unproved_O3_cold"
        _, dt_cold = run_cmd(
            f"'{RATTLE_BIN}' build -O3 --whole-program --unproved --threads {threads} --crate-name genbench "
            f"--output '{out_bin}' {lib_args} genbench='{rt_v0}',core,std && chmod +x '{out_bin}'"
        )
        wres["timings"]["rattle_unproved_O3_cold_stdlib"] = {
            "clean_s": round(dt_cold, 4),
            "binary_bytes": out_bin.stat().st_size,
        }
        print(f"  [{label:16s}] rattle_unproved_O3_cold      clean={dt_cold:.3f}s size={out_bin.stat().st_size:,}", flush=True)

        results["workloads"][label] = wres

    (OUT_DIR / "phase1_build_speed.json").write_text(json.dumps(results, indent=2))
    print("\n[1C] Saved phase1_build_speed.json", flush=True)


if __name__ == "__main__":
    main()
