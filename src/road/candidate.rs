use super::*;

pub(super) fn choose(m: &Model, seed: u64) -> (Plan, Trip) {
    policy(m, seed)
}
