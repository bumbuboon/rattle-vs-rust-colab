// B4: Unlawful Ord implementation violating reflexivity / antisymmetry.
// Comparing equal values returns Ordering::Less. Rust compiles cleanly without warning.
use std::cmp::Ordering;

#[derive(Eq, PartialEq, Clone, Copy)]
pub struct BadKey(pub u8);

impl PartialOrd for BadKey {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for BadKey {
    fn cmp(&self, other: &Self) -> Ordering {
        if self.0 == other.0 {
            Ordering::Less // Violates reflexivity & antisymmetry!
        } else {
            self.0.cmp(&other.0)
        }
    }
}

fn main() {
    let x = BadKey(7);
    let y = BadKey(7);
    let _ = std::hint::black_box(x.cmp(&y));
}
