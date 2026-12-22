// B3: Functional specification bug (off-by-one in search over a 2-element sorted pair).
// Intention: return Some(idx) iff a[idx] == key, else None.
// Bug: skips checking index 1 (off-by-one). Rust type-checks cleanly.
#[inline(never)]
pub fn find_in_pair(a: &[u8; 2], key: u8) -> Option<usize> {
    if a[0] == key {
        Some(0)
    } else {
        // Bug: forgot to check a[1] == key!
        None
    }
}

fn main() {
    let a = [10u8, 20u8];
    let _ = std::hint::black_box(find_in_pair(&a, 20));
}
