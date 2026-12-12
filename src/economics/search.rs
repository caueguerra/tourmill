use super::*;

pub(super) fn choose(m: &Model, market: &Market, _seed: u64) -> Answer {
    assert!(market.churn >= 0, "negative disruption price");
    myopic(m, market)
}
