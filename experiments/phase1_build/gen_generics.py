#!/usr/bin/env python3
"""Generate a generics-heavy Rust/Rattle-compatible benchmark program to compare
Rust monomorphization vs Rattle optional monomorphization compile times and binary sizes."""
import argparse
from pathlib import Path


def generate(num_types: int, num_fns: int, dialect: str, tweak: int = 0) -> str:
    lines = []
    if dialect == "rattle_native":
        lines.append("// Native Rattle generics stress test")
    else:
        lines.append("// Shared Rust / Rattle-dialect generics stress test")

    lines.append("trait Metric {")
    lines.append("    fn score(&self) -> usize;")
    lines.append("    fn mix(&self, x: usize) -> usize;")
    lines.append("}")
    lines.append("")

    for i in range(num_types):
        if dialect == "rattle_native":
            lines.append("#[derive(Drop)]")
        lines.append(f"struct T{i} {{ a: usize, b: usize }}")
        lines.append(f"impl Metric for T{i} {{")
        lines.append(f"    fn score(&self) -> usize {{ self.a.wrapping_mul({i + 3}).wrapping_add(self.b) }}")
        lines.append(f"    fn mix(&self, x: usize) -> usize {{ (self.a ^ x).wrapping_add(self.b.wrapping_mul({i + 5})) }}")
        lines.append("}")
    lines.append("")

    # Non-trivial generic functions combining two type parameters
    for k in range(num_fns):
        lines.append(f"fn kernel_{k}<A: Metric, B: Metric>(x: &A, y: &B, seed: usize) -> usize {{")
        lines.append(f"    let mut acc = seed.wrapping_add({k + 1 + (tweak if k == 0 else 0)});")
        lines.append("    let mut i = 0usize;")
        lines.append("    while i < 8 {")
        lines.append("        acc = x.mix(acc).wrapping_add(y.score());")
        lines.append("        acc = y.mix(acc).wrapping_add(x.score());")
        lines.append("        i += 1;")
        lines.append("    }")
        lines.append("    acc")
        lines.append("}")
    lines.append("")

    if dialect == "rattle_native":
        lines.append("#[unconfined]")
    lines.append("fn main() {")
    lines.append(f"    let mut total: usize = {tweak};")
    for i in range(num_types):
        lines.append(f"    let v{i} = T{i} {{ a: {i + 1}, b: {i * 7 + 3} }};")
    # Instantiate across many distinct (A, B) type pairs
    for k in range(num_fns):
        for i in range(num_types):
            j = (i + k + 1) % num_types
            lines.append(f"    total = total.wrapping_add(kernel_{k}(&v{i}, &v{j}, total));")
    lines.append('    println!("{}", total);')
    lines.append("}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--types", type=int, default=24)
    ap.add_argument("--fns", type=int, default=12)
    ap.add_argument("--dialect", choices=["rust", "rattle_native"], default="rust")
    ap.add_argument("--tweak", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(generate(args.types, args.fns, args.dialect, args.tweak))


if __name__ == "__main__":
    main()
