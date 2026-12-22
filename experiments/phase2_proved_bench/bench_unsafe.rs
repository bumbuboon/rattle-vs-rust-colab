// Identical workload to experiments/phase2_proved_bench/src/main.rt (unsafe get_unchecked Rust)
const TABLE_LEN: usize = 65536;
const QUERIES: usize = 2_000_000;

fn draw(state: &mut u64) -> usize {
    *state = (*state)
        .wrapping_mul(6364136223846793005u64)
        .wrapping_add(1442695040888963407u64);
    (*state >> 32) as usize
}

#[inline(never)]
pub fn binary_search_one(a: &[usize], key: usize) -> usize {
    let n = a.len();
    let mut lo = 0;
    let mut hi = n;
    unsafe {
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            if *a.get_unchecked(mid) < key {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        if lo < n && *a.get_unchecked(lo) == key {
            lo
        } else {
            n
        }
    }
}

fn main() {
    let mut table = vec![0usize; TABLE_LEN];
    let mut i = 0;
    while i < TABLE_LEN {
        table[i] = i * 2;
        i += 1;
    }

    let mut state: u64 = 42;
    let mut acc: usize = 0;
    let mut q = 0;
    while q < QUERIES {
        let key = draw(&mut state) % (2 * TABLE_LEN);
        acc = acc.wrapping_add(binary_search_one(&table, key));
        q += 1;
    }
    std::process::exit((acc & 255) as i32);
}
