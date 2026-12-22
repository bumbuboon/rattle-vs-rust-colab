#!/usr/bin/env python3
"""Provision Rattle (ngomes82/rattle-toolchain v0.1) and Rust toolchain on a Colab x86-64 Linux VM."""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

TOOLCHAIN_URL = "https://github.com/ngomes82/rattle-toolchain/releases/download/v0.1/rattle-toolchain-0.1-linux-amd64.tar.gz"
SHA256_URL = "https://github.com/ngomes82/rattle-toolchain/releases/download/v0.1/SHA256SUMS"
WORK = Path("/content/rattle_setup")
OPT_RATTLE = Path("/opt/rattle")


def run(cmd, **kwargs):
    print(f"+ {cmd}", flush=True)
    return subprocess.run(cmd, shell=True, check=True, **kwargs)


def extract_rattle_from_docker_tar(tar_path: Path):
    """Extract only opt/rattle and usr/local/bin from Docker save tarball layers."""
    extract_dir = WORK / "docker_tar"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True)

    print("Opening Docker image tarball...", flush=True)
    with tarfile.open(tar_path, "r:gz") as outer:
        outer.extractall(extract_dir)

    manifest = json.loads((extract_dir / "manifest.json").read_text())
    layers = manifest[0]["Layers"]
    print(f"Found {len(layers)} image layers; extracting /opt/rattle and /usr/local/bin...", flush=True)

    wanted_prefixes = ("opt/rattle", "usr/local/bin")
    extracted_count = 0
    for layer_rel in layers:
        layer_path = extract_dir / layer_rel
        with tarfile.open(layer_path, "r:*") as layer:
            for member in layer.getmembers():
                name = member.name.lstrip("./")
                if not any(name == p or name.startswith(p + "/") for p in wanted_prefixes):
                    continue
                base = os.path.basename(name)
                if base.startswith(".wh."):
                    target_name = base[4:]
                    target_path = Path("/") / os.path.dirname(name) / target_name
                    if target_path.exists() or target_path.is_symlink():
                        if target_path.is_dir() and not target_path.is_symlink():
                            shutil.rmtree(target_path)
                        else:
                            target_path.unlink()
                    continue
                dest = Path("/") / name
                if member.isdir():
                    dest.mkdir(parents=True, exist_ok=True)
                elif member.issym():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if dest.exists() or dest.is_symlink():
                        dest.unlink()
                    os.symlink(member.linkname, dest)
                    extracted_count += 1
                elif member.islnk():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    link_target = Path("/") / member.linkname.lstrip("./")
                    if dest.exists() or dest.is_symlink():
                        dest.unlink()
                    os.link(link_target, dest)
                    extracted_count += 1
                elif member.isfile():
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if dest.exists() or dest.is_symlink():
                        dest.unlink()
                    with layer.extractfile(member) as src, open(dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.chmod(dest, member.mode & 0o777)
                    extracted_count += 1

    shutil.rmtree(extract_dir)
    print(f"Extracted {extracted_count} files/links into /opt/rattle and /usr/local/bin.", flush=True)


def main():
    t0 = time.time()
    WORK.mkdir(parents=True, exist_ok=True)

    # 1. System tools needed by Rattle/Bazel/analysis
    run("apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq build-essential binutils musl-tools lld gawk zstd > /dev/null")

    # 2. Download & verify Rattle prebuilt toolchain if not already extracted
    rattle_bin = Path("/opt/rattle/rattle/build/rattle")
    if not rattle_bin.exists():
        tar_path = WORK / "rattle-toolchain-0.1-linux-amd64.tar.gz"
        sha_path = WORK / "SHA256SUMS"
        if not sha_path.exists():
            run(f"curl -fsSL '{SHA256_URL}' -o '{sha_path}'")
        if not tar_path.exists():
            run(f"curl -fsSL '{TOOLCHAIN_URL}' -o '{tar_path}'")
        run(f"cd '{WORK}' && sha256sum -c SHA256SUMS")
        extract_rattle_from_docker_tar(tar_path)
        tar_path.unlink(missing_ok=True)
    else:
        print("Rattle toolchain already present at /opt/rattle.", flush=True)

    # Verify extracted binaries against bundled checksums
    run("cd /opt/rattle/rattle && sha256sum -c /opt/rattle/binaries.sha256")

    # 3. Install Rust toolchain (stable + clippy)
    cargo_bin = Path.home() / ".cargo" / "bin"
    if not (cargo_bin / "rustc").exists():
        run("curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile default")

    env = os.environ.copy()
    env["PATH"] = f"{cargo_bin}:/opt/rattle/rattle/build:/usr/local/bin:{env['PATH']}"

    print("\n=== Toolchain Verification ===", flush=True)
    for cmd in [
        "rustc --version --verbose | head -n 8",
        "cargo clippy --version",
        "bazel --version",
        "ls -lh /opt/rattle/rattle/build/rattle /usr/local/bin/antt /usr/local/bin/bazel",
        "/opt/rattle/rattle/build/rattle --help | head -n 25",
    ]:
        run(cmd, env=env)

    # Record environment metadata
    meta = {
        "uname": subprocess.check_output("uname -a", shell=True, text=True).strip(),
        "lscpu": subprocess.check_output("lscpu", shell=True, text=True),
        "mem": subprocess.check_output("free -b", shell=True, text=True),
        "os_release": Path("/etc/os-release").read_text(),
        "rustc_version": subprocess.check_output("rustc --version --verbose", shell=True, text=True, env=env),
        "rattle_sha256": subprocess.check_output("sha256sum /opt/rattle/rattle/build/rattle", shell=True, text=True).strip(),
        "antt_sha256": subprocess.check_output("sha256sum /usr/local/bin/antt", shell=True, text=True).strip(),
        "bazel_version": subprocess.check_output("bazel --version", shell=True, text=True, env=env).strip(),
    }
    Path("/content/env_meta.json").write_text(json.dumps(meta, indent=2))
    print(f"\nSetup completed in {time.time() - t0:.1f}s.", flush=True)


if __name__ == "__main__":
    main()
