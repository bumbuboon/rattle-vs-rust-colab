// B2: Classic binary-search midpoint overflow `(lo + hi) / 2`.
// Rust release builds compile cleanly and silently wrap when lo + hi >= usize::MAX.
#[inline(never)]
pub fn midpoint(lo: usize, hi: usize) -> usize {
    if lo <= hi {
        (lo + hi) / 2
    } else {
        lo
    }
}

fn main() {
    let lo = usize::MAX - 10;
    let hi = usize::MAX - 2;
    let _ = std::hint::black_box(midpoint(lo, hi));
}
