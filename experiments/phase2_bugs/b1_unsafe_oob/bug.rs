// B1: Out-of-bounds unchecked slice read inside an `unsafe` block.
// Rust (`rustc -O3` and `cargo clippy -- -D warnings`) compiles this cleanly; runtime behavior is UB.
#[inline(never)]
pub fn read_oob(arr: &[u8]) -> u8 {
    unsafe { *arr.get_unchecked(4) }
}

fn main() {
    let data = [10u8, 20, 30, 40];
    let _ = std::hint::black_box(read_oob(&data));
}
