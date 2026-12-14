//! Preserve the original beam expansion, but only clone the surviving plans.
use super::*;

#[cfg(test)]
include!(concat!(env!("OUT_DIR"), "/reference_beam.rs"));

#[test]
fn preserves_ordered_children_including_ties_and_skips() {
    for seed in [0, 7, 314159] {
        let (state, ..) = super::parse(&crate::tests::request(seed));
        let m = Model::new(&state, Instant::now() + Duration::from_secs(30));
        for cap in 0..=state.new.len() {
            let mut parents = vec![(state.plan.clone(), vec![])];
            for (step, &v) in state.new.iter().enumerate() {
                let reference =
                    reference_beam(&m, parents.clone(), v, &state.new, step, &state.new[..cap]);
                parents = expand(&m, parents, v, state.new.len() - step, cap);
                assert_eq!(parents, reference);
            }
        }
    }
}

struct Child {
    parent: usize,
    slot: Option<Slot>,
    count: usize,
    cost: f64,
}

pub(super) fn expand(
    m: &Model,
    mut beam: Vec<(Plan, Trip)>,
    v: usize,
    remaining: usize,
    incumbent: usize,
) -> Vec<(Plan, Trip)> {
    let mut children = Vec::new();
    let mut slots = Vec::new();
    let mut costs = Vec::new();
    for (index, (plan, jobs)) in beam.iter_mut().enumerate() {
        // The frozen beam only visits the first slot per driver. Discover
        // those directly, then restore the stable global insertion order.
        slots.clear();
        costs.clear();
        let route_cost = |i, trips: &[Trip]| {
            let (d, end) = m.route(i, trips).unwrap();
            d + 0.005 * (end - m.state.now).powi(2)
        };
        for (i, trips) in plan.iter_mut().enumerate() {
            costs.push(route_cost(i, trips));
            let key = SlotCache::key(Rank::Distance, i, v, trips);
            if let Some((slot, _)) = m
                .cache
                .lookup(key, || m.best_slot(i, trips, v, Rank::Distance))
            {
                slots.push(slot);
            }
        }
        slots.sort_by(|a, b| {
            a.extra
                .total_cmp(&b.extra)
                .then(a.finish.total_cmp(&b.finish))
        });
        for &slot in &slots {
            let i = slot.i;
            let fresh = slot.k == plan[i].len();
            slot.put(plan, v);
            // Sum in driver order, not as a delta. Subtracting the old
            // driver's cost from the total can change floating-point ties.
            let original = costs[i];
            costs[i] = route_cost(i, &plan[i]);
            children.push(Child {
                parent: index,
                slot: Some(slot),
                count: jobs.len() + 1,
                cost: costs.iter().sum(),
            });
            costs[i] = original;
            if fresh {
                plan[i].pop();
            } else {
                plan[i][slot.k].remove(slot.j);
            }
        }
        if jobs.len() + remaining > incumbent {
            children.push(Child {
                parent: index,
                slot: None,
                count: jobs.len(),
                cost: costs.iter().sum(),
            });
        }
    }
    children.sort_by(|a, b| b.count.cmp(&a.count).then(a.cost.total_cmp(&b.cost)));
    children
        .into_iter()
        .take(20)
        .map(|child| {
            let (mut plan, mut jobs) = beam[child.parent].clone();
            if let Some(slot) = child.slot {
                slot.put(&mut plan, v);
                jobs.push(v);
            }
            (plan, jobs)
        })
        .collect()
}
