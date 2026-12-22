// Identical algorithms to main_safe.rs, replacing slice indexing inside the 5
// timed functions with unsafe get_unchecked / get_unchecked_mut to isolate the
// runtime cost of bounds checks from compiler codegen quality.
use std::io::Write;
use std::time::Instant;

const N: usize = 500_000;
const M: usize = 1_000_000;
const Q: usize = 250_000;
const V: usize = 200_000;
const DEG: usize = 6;
const INF: usize = 1_000_000_000;

fn draw(state: &mut u64) -> usize {
    *state = (*state).wrapping_mul(6364136223846793005u64).wrapping_add(1442695040888963407u64);
    (*state >> 32) as usize
}

#[inline(never)]
fn quick(a: &mut [usize], lo: usize, hi: usize) {
    if hi - lo <= 1 { return; }
    unsafe {
        let p = *a.get_unchecked(lo + (hi - lo) / 2);
        let mut i = lo;
        let mut j = hi;
        loop {
            while *a.get_unchecked(i) < p { i += 1; }
            while *a.get_unchecked(j - 1) > p { j -= 1; }
            if i >= j { break; }
            j -= 1;
            let t = *a.get_unchecked(i);
            *a.get_unchecked_mut(i) = *a.get_unchecked(j);
            *a.get_unchecked_mut(j) = t;
            i += 1;
            if i >= j { break; }
        }
        if j > lo + 1 { quick(a, lo, j); }
        if i + 1 < hi { quick(a, i, hi); }
    }
}

#[inline(never)]
fn merge(a: &mut [usize], tmp: &mut [usize], lo: usize, hi: usize) {
    if hi - lo <= 1 { return; }
    let mid = lo + (hi - lo) / 2;
    merge(a, tmp, lo, mid);
    merge(a, tmp, mid, hi);
    unsafe {
        let mut i = lo;
        let mut j = mid;
        let mut k = lo;
        while k < hi {
            if j == hi || (i < mid && *a.get_unchecked(i) <= *a.get_unchecked(j)) {
                *tmp.get_unchecked_mut(k) = *a.get_unchecked(i);
                i += 1;
            } else {
                *tmp.get_unchecked_mut(k) = *a.get_unchecked(j);
                j += 1;
            }
            k += 1;
        }
        k = lo;
        while k < hi {
            *a.get_unchecked_mut(k) = *tmp.get_unchecked(k);
            k += 1;
        }
    }
}

#[inline(never)]
fn search(a: &[usize], keys: &[usize], out: &mut [usize]) {
    let n = a.len();
    let qn = keys.len();
    unsafe {
        let mut q = 0;
        while q < qn {
            let key = *keys.get_unchecked(q);
            let mut lo = 0;
            let mut hi = n;
            while lo < hi {
                let mid = lo + (hi - lo) / 2;
                if *a.get_unchecked(mid) < key { lo = mid + 1; } else { hi = mid; }
            }
            *out.get_unchecked_mut(q) = if lo < n && *a.get_unchecked(lo) == key { lo } else { n };
            q += 1;
        }
    }
}

#[inline(never)]
fn bfs(edges: &[usize], dist: &mut [usize], queue: &mut [usize]) {
    unsafe {
        *dist.get_unchecked_mut(0) = 0;
        *queue.get_unchecked_mut(0) = 0;
        let mut head = 0;
        let mut tail = 1;
        while head < tail {
            let u = *queue.get_unchecked(head);
            head += 1;
            let next = *dist.get_unchecked(u) + 1;
            let mut e = u * DEG;
            let end = e + DEG;
            while e < end {
                let v = *edges.get_unchecked(e);
                if *dist.get_unchecked(v) == INF {
                    *dist.get_unchecked_mut(v) = next;
                    *queue.get_unchecked_mut(tail) = v;
                    tail += 1;
                }
                e += 1;
            }
        }
    }
}

#[inline(never)]
fn dijkstra(edges: &[usize], weights: &[usize], dist: &mut [usize], heap: &mut [usize]) {
    unsafe {
        *dist.get_unchecked_mut(0) = 0;
        *heap.get_unchecked_mut(0) = 0;
        let mut len = 1;
        while len > 0 {
            let top = *heap.get_unchecked(0);
            len -= 1;
            let last = *heap.get_unchecked(len);
            let mut i = 0;
            while 2 * i + 1 < len {
                let mut child = 2 * i + 1;
                if child + 1 < len && *heap.get_unchecked(child + 1) < *heap.get_unchecked(child) {
                    child += 1;
                }
                if last <= *heap.get_unchecked(child) { break; }
                *heap.get_unchecked_mut(i) = *heap.get_unchecked(child);
                i = child;
            }
            *heap.get_unchecked_mut(i) = last;
            let u = top % V;
            let d = top / V;
            if d == *dist.get_unchecked(u) {
                let mut e = u * DEG;
                let end = e + DEG;
                while e < end {
                    let v = *edges.get_unchecked(e);
                    let alt = d + *weights.get_unchecked(e);
                    if alt < *dist.get_unchecked(v) {
                        *dist.get_unchecked_mut(v) = alt;
                        let item = alt * V + v;
                        let mut slot = len;
                        len += 1;
                        while slot > 0 {
                            let parent = (slot - 1) / 2;
                            if *heap.get_unchecked(parent) <= item { break; }
                            *heap.get_unchecked_mut(slot) = *heap.get_unchecked(parent);
                            slot = parent;
                        }
                        *heap.get_unchecked_mut(slot) = item;
                    }
                    e += 1;
                }
            }
        }
    }
}

fn emit(a: &[usize]) {
    let mut bytes = Vec::with_capacity(a.len() * 4);
    for &x in a {
        assert!(x <= 4294967295usize);
        bytes.extend_from_slice(&(x as u32).to_le_bytes());
    }
    std::io::stdout().write_all(&bytes).unwrap();
}

fn main() {
    let mut state: u64 = std::env::args().nth(1).unwrap().parse().unwrap();
    let mut a = vec![0usize; N];
    let mut b = vec![0usize; N];
    let mut tmp = vec![1usize; N];
    for i in 0..N { a[i] = draw(&mut state); b[i] = a[i]; }
    let start = Instant::now();
    quick(&mut a, 0, N);
    let t1 = start.elapsed().as_nanos();
    let start = Instant::now();
    merge(&mut b, &mut tmp, 0, N);
    let t2 = start.elapsed().as_nanos();

    let mut table = vec![0usize; M];
    let mut keys = vec![0usize; Q];
    let mut out = vec![1usize; Q];
    for i in 0..M { table[i] = i * 2; }
    for i in 0..Q { keys[i] = draw(&mut state) % (2 * M); }
    let start = Instant::now();
    search(&table, &keys, &mut out);
    let t3 = start.elapsed().as_nanos();

    let mut edges = vec![0usize; V * DEG];
    let mut weights = vec![0usize; V * DEG];
    for e in 0..V * DEG {
        edges[e] = if e % DEG == 0 { (e / DEG + 1) % V } else { draw(&mut state) % V };
        weights[e] = 1 + draw(&mut state) % 100;
    }
    let mut dist1 = vec![INF; V];
    let mut queue = vec![1usize; V];
    let start = Instant::now();
    bfs(&edges, &mut dist1, &mut queue);
    let t4 = start.elapsed().as_nanos();

    let mut dist2 = vec![INF; V];
    let mut heap = vec![1usize; V * DEG + 1];
    let start = Instant::now();
    dijkstra(&edges, &weights, &mut dist2, &mut heap);
    let t5 = start.elapsed().as_nanos();
    eprintln!("{} {} {} {} {}", t1, t2, t3, t4, t5);
    emit(&a);
    emit(&b);
    emit(&out);
    emit(&dist1);
    emit(&dist2);
}
