// B5: Classic binary-search non-termination bug (`lo = mid` instead of `lo = mid + 1`).
// When hi == lo + 1 and a[mid] < key, mid == lo, causing an infinite loop.
// Rust compiles cleanly with zero warnings (including clippy -D warnings).
#[inline(never)]
pub fn search_infinite_loop(a: &[usize], key: usize) -> usize {
    let mut lo = 0;
    let mut hi = a.len();
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        if a[mid] < key {
            lo = mid; // BUG: should be mid + 1! Infinite loop when hi == lo + 1.
        } else {
            hi = mid;
        }
    }
    lo
}

fn main() {
    let a = [10usize, 20, 30];
    // Safe input so main doesn't hang if executed; bug exists for key > 30.
    let _ = std::hint::black_box(search_infinite_loop(&a, 5));
}
