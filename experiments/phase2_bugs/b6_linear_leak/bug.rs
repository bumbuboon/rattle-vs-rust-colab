// B6: Dropped transaction handle without commit/rollback on an early-return path.
// Even with #[must_use], Rust allows silently dropping an affine value once bound to a variable.
#[must_use]
pub struct TxHandle {
    pub id: u64,
}

impl TxHandle {
    pub fn begin(id: u64) -> Self {
        Self { id }
    }
    pub fn commit(self) -> u64 {
        self.id
    }
}

#[inline(never)]
pub fn process_tx(id: u64, abort_early: bool) -> u64 {
    let tx = TxHandle::begin(id);
    if abort_early {
        // Bug: forgot to call tx.commit() or rollback(); tx is silently dropped!
        return 0;
    }
    tx.commit()
}

fn main() {
    let _ = std::hint::black_box(process_tx(42, true));
}
