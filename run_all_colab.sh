#!/usr/bin/env bash
# Reproducible end-to-end runner for Phase 1 & Phase 2 via Google Colab CLI.
# Usage:
#   ./run_all_colab.sh [session_name] [--gpu L4]
set -euo pipefail

cd "$(dirname "$0")"
SESSION="${1:-rattle-repro}"
shift || true
EXTRA_NEW_ARGS=("$@")

mkdir -p results

cleanup() {
  echo "[run_all_colab] Stopping Colab session '${SESSION}'..."
  colab stop -s "${SESSION}" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "[1/6] Provisioning Colab VM '${SESSION}'..."
colab new -s "${SESSION}" "${EXTRA_NEW_ARGS[@]}"

echo "[2/6] Installing Rattle toolchain (ngomes82/rattle-toolchain v0.1) and Rust..."
colab exec -s "${SESSION}" --timeout 600 -f scripts/setup_colab.py

echo "[3/6] Uploading experiment suites..."
tar -czf /tmp/exp_all.tar.gz -C experiments phase1_perf phase1_build phase2_proved_bench phase2_bugs
colab upload -s "${SESSION}" /tmp/exp_all.tar.gz /content/exp_all.tar.gz
colab exec -s "${SESSION}" --timeout 60 << 'EOF'
import subprocess
subprocess.run("mkdir -p /content/exp && tar -xzf /content/exp_all.tar.gz -C /content/exp", shell=True, check=True)
EOF

echo "[4/6] Running Phase 1 (Performance Factor Decomposition + objdump + Build Speed)..."
colab exec -s "${SESSION}" --timeout 1800 -f scripts/run_phase1.py
colab exec -s "${SESSION}" --timeout 1800 -f scripts/run_phase1c_build.py
colab exec -s "${SESSION}" --timeout 60 << 'EOF'
import subprocess
subprocess.run("tar -czf /content/phase1_results.tar.gz -C /content env_meta.json results_phase1", shell=True, check=True)
EOF
colab download -s "${SESSION}" /content/phase1_results.tar.gz results/phase1_results.tar.gz
tar -xzf results/phase1_results.tar.gz -C results/
cp -f results/results_phase1/* results/ && rm -rf results/results_phase1

echo "[5/6] Warming //library/core Bazel proof cache (NOTE: ~38 min on 2 vCPU; ~5 min on 12 vCPU)..."
colab exec -s "${SESSION}" --timeout 3600 << 'EOF'
import subprocess, os
env = os.environ.copy()
env["PATH"] = "/root/.cargo/bin:/opt/rattle/rattle/build:/usr/local/bin:" + env["PATH"]
subprocess.run("bazel build --jobs=$(nproc) //tests/programs/operations:operations", shell=True, cwd="/opt/rattle/rattle", env=env, check=True)
EOF

echo "[6/6] Running Phase 2 (Proved O3 Binary Search + 6 Bug-Injection Tests)..."
colab exec -s "${SESSION}" --timeout 1800 -f scripts/run_phase2.py
colab exec -s "${SESSION}" --timeout 60 << 'EOF'
import subprocess
subprocess.run("tar -czf /content/phase2_results.tar.gz -C /content results_phase2", shell=True, check=True)
EOF
colab download -s "${SESSION}" /content/phase2_results.tar.gz results/phase2_results.tar.gz
tar -xzf results/phase2_results.tar.gz -C results/
cp -f results/results_phase2/* results/ && rm -rf results/results_phase2

echo "[Done] All raw results saved under results/. Running local summary:"
python3 scripts/analyze_results.py
