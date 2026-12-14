// Only these two rankings have callers that need just the first result and
// (sometimes) the next result from a different truck. Keep the full sorted
// Model::slots for priced alternatives and other full scans.
#[derive(Clone, Copy)]
enum Rank {
    Distance,
    Road(u8),
}

type Choice = (Slot, f64);

// One cache per immutable snapshot. A hash collision evicts an entry, never
// aliases it. A nonzero tag with no choice is a cached infeasible placement.
struct SlotCache(Vec<std::cell::Cell<(u128, Option<Choice>)>>);

impl SlotCache {
    const SIZE: usize = 2048;

    fn new() -> Self {
        Self(vec![std::cell::Cell::new((0, None)); Self::SIZE])
    }

    // Pack whole bytes: nonzero ranking, truck, request, then a zero delimiter
    // before EACH trip (including the onboard suffix). Never truncate a key.
    fn key(rank: Rank, i: usize, v: usize, trips: &[Trip]) -> Option<u128> {
        let prefix = match rank {
            Rank::Distance => 1,
            Rank::Road(weight) => weight.checked_add(2)?,
        };
        let mut key = (u128::from(prefix) << 16)
            | (u128::from(u8::try_from(i).ok()?) << 8)
            | u128::from(u8::try_from(v).ok()?);
        let mut remaining = 13;
        for trip in trips {
            if trip.len() >= remaining {
                return None;
            }
            remaining -= 1 + trip.len();
            key <<= 8;
            for &job in trip {
                if !(1..=255).contains(&job) {
                    return None;
                }
                key = (key << 8) | job as u128;
            }
        }
        Some(key)
    }

    fn lookup(
        &self,
        key: Option<u128>,
        compute: impl FnOnce() -> Option<Choice>,
    ) -> Option<Choice> {
        let Some(key) = key else { return compute() };
        let folded = key as u64 ^ ((key >> 64) as u64).rotate_left(23);
        let hash = folded.wrapping_mul(0x9e3779b97f4a7c15);
        let entry = &self.0[(hash >> (64 - Self::SIZE.ilog2())) as usize];
        let (tag, value) = entry.get();
        if tag == key {
            return value;
        }
        let value = compute();
        entry.set((key, value));
        value
    }
}

// Strict comparisons in traversal order reproduce both stable sorts, even
// when different drivers or multiple positions have identical costs.
fn precedes((slot, score): Choice, current: Option<Choice>) -> bool {
    current.is_none_or(|(other, cost)| {
        score
            .total_cmp(&cost)
            .then(slot.extra.total_cmp(&other.extra))
            .then(slot.finish.total_cmp(&other.finish))
            .is_lt()
    })
}

impl Model<'_> {
    fn first_two(&self, plan: &mut Plan, v: usize, rank: Rank) -> (Option<Choice>, Option<Choice>) {
        let mut first = None;
        let mut second = None;
        for (i, trips) in plan.iter_mut().enumerate() {
            // Only road::placement applies the direct-to-depot time screen.
            if let Rank::Road(_) = rank {
                let truck = &self.state.trucks[i];
                let earliest = truck.available
                    + if truck.node == 0 {
                        0.
                    } else {
                        self.d[truck.node][0] + self.state.reload
                    };
                if earliest + self.d[0][v] > self.state.jobs[v].due + EPS {
                    continue;
                }
            }
            let key = SlotCache::key(rank, i, v, trips);
            let choice = self.cache.lookup(key, || self.best_slot(i, trips, v, rank));
            if let Some(x) = choice {
                if precedes(x, first) {
                    second = first;
                    first = Some(x);
                } else if precedes(x, second) {
                    second = Some(x);
                }
            }
        }
        (first, second)
    }

    fn best_slot(&self, i: usize, trips: &[Trip], v: usize, rank: Rank) -> Option<Choice> {
        let mut best = None;
        self.visit_slots(i, trips, v, |slot, time| {
            let score = match rank {
                Rank::Distance => slot.extra,
                Rank::Road(weight) => slot.extra + f64::from(weight) * (slot.finish - time),
            };
            let choice = (slot, score);
            if precedes(choice, best) {
                best = Some(choice);
            }
        });
        best
    }
}
