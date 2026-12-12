use super::*;

pub(super) fn choose(m: &Model, market: &Market, _seed: u64) -> Answer {
    myopic(m, market)
}
