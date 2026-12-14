//! Compile the unoptimized road, economics and service paths in this namespace
//! so the same synthetic wire request can be run through both implementations.
#![allow(dead_code)] // The private reference copy also defines the public Wave 5 API.
include!(concat!(env!("OUT_DIR"), "/reference.rs"));
#[path = "../road/candidate.rs"]
mod candidate;
// This copy binds to the reference Model, not the cache-enabled crate root.
#[allow(clippy::duplicate_mod)]
#[path = "../economics/controls.rs"]
mod controls;
#[path = "../economics/search.rs"]
mod economic;
#[path = "../service/search.rs"]
mod search;
use controls::*;
include!(concat!(env!("OUT_DIR"), "/parse.rs"));

use crate::{Choice, Rank, SlotCache};
use std::fmt::Write;

// Truck zero carries a locked suffix, the other two start at the depot.
// Include an old queued trip and two courier-only jobs competing for one
// quote slot. Ordered fallback favors 9, while book favors the higher margin 10.
pub(super) fn request(seed: u64) -> Vec<u8> {
    let n = 11;
    let mut line = format!("{seed} 2 80 3 4 3 {n}");
    for v in 0..n {
        let demand = if v >= 9 { 5 } else { 1 + v % 2 };
        let due = if v == 9 { 18 } else { 75 };
        write!(line, " {v} 0 1 {} {due} 1 {demand}", v % 3 * 5).unwrap();
    }
    line.push_str(" 5 6 7 8 9 10 0");
    line.push_str(" 1 5 3 1 5 2 2 3 2 2 2 3 2 4 5");
    line.push_str(" 0 2 0 0 2 0 1 0 0 2 0 0 2 0 1 0");
    line.push_str(" 80 1200 28 20 20 1");
    for v in 6..n {
        write!(line, " {} 25 0 1 70 6 5 16 6", 100 * (v - 5)).unwrap();
    }
    line.push_str(" 0 0 0 0\n");
    let mut buf = line.into_bytes();
    for scale in [60000u32, 300000] {
        for i in 0..n {
            for j in 0..n {
                // Directed, fractional costs, or a completely tied matrix.
                let word = if i == j || seed == 0 {
                    0
                } else {
                    scale * 4 + ((i * 91273 + j * 21991) as u32 ^ seed as u32) % (scale * 3)
                };
                buf.extend(word.to_le_bytes());
            }
        }
    }
    buf
}

fn bits((s, score): Choice) -> (usize, usize, usize, u64, u64, u64) {
    (
        s.i,
        s.k,
        s.j,
        s.extra.to_bits(),
        s.finish.to_bits(),
        score.to_bits(),
    )
}

fn check_slots(m: &crate::Model, plan: &mut Plan, v: usize, rank: Rank) {
    let original = plan.clone();
    let sorted: Vec<Choice> = match rank {
        Rank::Distance => m.slots(plan, v).into_iter().map(|s| (s, s.extra)).collect(),
        Rank::Road(weight) => {
            let base: Vec<_> = plan
                .iter()
                .enumerate()
                .map(|(i, t)| m.route(i, t).unwrap())
                .collect();
            crate::candidate::placement(m, plan, v, &base, f64::from(weight))
        }
    };
    let first = sorted.first().copied();
    let other = first.and_then(|(s, _)| sorted.iter().copied().find(|(t, _)| t.i != s.i));
    for _ in 0..2 {
        let (a, b) = m.first_two(plan, v, rank);
        assert_eq!(
            (a.map(bits), b.map(bits)),
            (first.map(bits), other.map(bits))
        );
        assert_eq!(*plan, original);
    }
}

#[test]
fn cached_results_match_both_stable_sorts() {
    for seed in [0, 7, 315_219, u64::MAX] {
        let (mut state, ..) = crate::parse(&request(seed));
        // Make two manifests equal-cost and vary the number of feasible
        // drivers. With zero travel time, ties include positions within a trip.
        state.plan[1].push(vec![6]);
        state.plan[2].push(vec![7]);
        state.jobs[9].demand = 1;
        state.jobs[9].due = 9.;
        let m = crate::Model::new(&state, Instant::now() + Duration::from_secs(60));
        let mut plan = state.plan.clone();
        for _ in 0..2 {
            for v in 8..=10 {
                check_slots(&m, &mut plan, v, Rank::Distance);
                for weight in 0..=3 {
                    check_slots(&m, &mut plan, v, Rank::Road(weight));
                }
            }
            plan[0][0].reverse();
            plan[0].truncate(1);
            plan[0].extend([vec![4], vec![5]]);
        }
    }
}

#[test]
fn only_road_ranking_applies_the_direct_time_screen() {
    let (mut state, ..) = crate::parse(&request(0));
    // On this deliberately nonmetric matrix, visiting 6 before 8 is fast
    // enough even though a direct departure would miss the window.
    state.plan[1].push(vec![6]);
    state.jobs[8].due = 12.;
    state.minutes[0][8] = 20.;
    let m = crate::Model::new(&state, Instant::now() + Duration::from_secs(60));
    let mut plan = state.plan.clone();
    check_slots(&m, &mut plan, 8, Rank::Distance);
    check_slots(&m, &mut plan, 8, Rank::Road(0));
    assert!(m.first_two(&mut plan, 8, Rank::Distance).0.is_some());
    assert!(m.first_two(&mut plan, 8, Rank::Road(0)).0.is_none());
}

#[test]
fn keys_cover_all_boundaries_and_fall_back_without_truncation() {
    let key = |trips: &[Trip]| SlotCache::key(Rank::Distance, 0, 7, trips);
    let original = key(&[vec![1, 2], vec![3]]).unwrap();
    for trips in [
        vec![vec![1], vec![2, 3]],
        vec![vec![2, 1], vec![3]],
        vec![vec![], vec![1, 2, 3]],
    ] {
        assert_ne!(original, key(&trips).unwrap());
    }
    assert!(key(&[vec![1; 12]]).is_some());
    assert!(key(&[vec![1; 13]]).is_none());
    assert!(key(&[vec![0]]).is_none());
    assert!(key(&[vec![256]]).is_none());
    assert!(SlotCache::key(Rank::Distance, 256, 7, &[]).is_none());
    assert!(SlotCache::key(Rank::Distance, 0, 256, &[]).is_none());
    let cache = SlotCache::new();
    let _ = cache.lookup(Some(original), || None);
    assert!(cache
        .lookup(Some(original), || panic!("missed negative entry"))
        .is_none());
    let mut called = false;
    cache.lookup(None, || {
        called = true;
        None
    });
    assert!(called);
}

#[test]
fn a_hash_collision_only_evicts() {
    // Force two keys to have identical folded bits (high half rotated by 23).
    let mut jobs: Trip = (1..=9).collect();
    let a = SlotCache::key(Rank::Distance, 0, 10, &[vec![], jobs.clone()]).unwrap();
    jobs[0] ^= 1 << 1;
    jobs[5] ^= 1;
    let b = SlotCache::key(Rank::Distance, 0, 10, &[vec![], jobs]).unwrap();
    assert_ne!(a, b);
    let cache = SlotCache::new();
    let mut calls = 0;
    for key in [a, a, b, a] {
        cache.lookup(Some(key), || {
            calls += 1;
            None
        });
    }
    assert_eq!(calls, 3);
}

#[test]
fn full_seeded_search_matches_frozen_paths() {
    for seed in [0, 1, 90210, u64::MAX] {
        let buf = request(seed);
        let (state, q, seed, recent) = parse(&buf);
        let (fast, market, _, counts) = crate::parse(&buf);
        let end = Instant::now() + Duration::from_secs(60);
        let m = Model::new(&state, end);
        let optimized = crate::Model::new(&fast, end);
        assert_eq!(
            candidate::choose(&m, seed),
            crate::candidate::choose(&optimized, seed)
        );
        for (a, b) in [
            (
                economic::choose(&m, &q, seed),
                crate::economic::choose(&optimized, &market, seed),
            ),
            (
                search::choose(&m, &q, seed, &recent),
                crate::search::choose(&optimized, &market, seed, &counts),
            ),
        ] {
            assert_eq!(
                (a.plan, a.internal, a.external, a.declined),
                (b.plan, b.internal, b.external, b.declined),
                "seed {seed}"
            );
        }
        assert!(!m.done() && !optimized.done());
    }
}

// Oracle: replay each trial from the truck's lock endpoint. No slot, label,
// cache or insertion helper participates in building the expected list.
fn check_replay(state: &crate::Snapshot, v: usize) -> usize {
    let m = crate::Model::new(state, Instant::now() + Duration::from_secs(60));
    let mut expected = vec![];
    for (i, trips) in state.plan.iter().enumerate() {
        let base = m.route(i, trips).unwrap().0;
        for k in 1..=trips.len() {
            for j in 0..=trips.get(k).map_or(0, Vec::len) {
                let mut trial = trips.clone();
                if k == trips.len() {
                    trial.push(vec![]);
                }
                trial[k].insert(j, v);
                if let Some((cost, finish)) = m.route(i, &trial) {
                    let extra = cost - base;
                    expected.push(crate::Slot {
                        i,
                        k,
                        j,
                        extra,
                        finish,
                    });
                }
            }
        }
    }
    expected.sort_by(|a, b| {
        a.extra
            .total_cmp(&b.extra)
            .then(a.finish.total_cmp(&b.finish))
    });
    // Prime the same model with a different set of trip boundaries before
    // the full scan, exercising label invalidation as well as reuse.
    let mut locked = state.plan.clone();
    for trips in &mut locked {
        trips.truncate(1);
    }
    m.slots(&mut locked, v);
    let mut plan = state.plan.clone();
    let actual = m.slots(&mut plan, v);
    assert_eq!(plan, state.plan);
    assert_eq!(actual.len(), expected.len());
    let tuple = |s: &crate::Slot| bits((*s, s.extra));
    for (a, b) in actual.iter().zip(&expected) {
        assert_eq!(tuple(a), tuple(b));
    }
    let first = expected.first();
    let other = first.and_then(|a| expected.iter().find(|b| b.i != a.i));
    let (a, b) = m.first_two(&mut plan, v, Rank::Distance);
    assert_eq!(
        (a.map(bits), b.map(bits)),
        (first.map(tuple), other.map(tuple))
    );
    assert_eq!(plan, state.plan);
    // The Road arm uses the original screened, full-replay placement oracle.
    for weight in 0..=3 {
        check_slots(&m, &mut plan, v, Rank::Road(weight));
    }
    expected.len()
}

#[test]
fn replay_directed_trips_waits_and_capacity() {
    for seed in 1..=24 {
        let (mut s, ..) = crate::parse(&request(seed * 39107));
        // Empty locked suffix away from the depot: return and reload before
        // [2,3]. The depot truck instead skips both before its first trip.
        s.trucks[0].onboard.clear();
        s.trucks[0].load = 0;
        s.plan[0] = vec![vec![], vec![2, 3], vec![4], vec![5]];
        s.plan[1].push(vec![6, 7]);
        s.new = vec![8, 9, 10];
        s.reload = 2.7;
        s.jobs[5].open = 59.1;
        s.jobs[8].demand = 1 + seed as usize % 3;
        s.jobs[8].due = 15. + (seed % 7) as f64 * 9.;
        s.minutes[0][8] = 21.3;
        s.minutes[6][8] = 0.17;
        s.distance[6][7] = 37.9;
        s.distance[8][7] = 0.2;
        check_replay(&s, 8);
        assert_eq!(check_replay(&s, 10), 0);
    }
}

#[test]
fn replay_one_ulp_across_due_and_close_tolerances() {
    let (mut s, ..) = crate::parse(&request(0));
    s.trucks.remove(0);
    s.trucks.truncate(1);
    s.plan = vec![vec![vec![], vec![4], vec![5]]];
    for v in [4, 5, 8] {
        s.jobs[v].open = 0.;
    }
    // Start 2, unit service, reload 3. All four existing-trip insertions
    // finish at 8. Whichever job ends the second trip starts at 7.
    let due = 7. - crate::EPS;
    let close = 8. - crate::EPS;
    s.jobs[5].due = due;
    s.jobs[8].due = due;
    s.close = close;
    assert_eq!(check_replay(&s, 8), 4);
    s.jobs[5].due = due.next_down();
    assert_eq!(check_replay(&s, 8), 1);
    s.jobs[5].due = due;
    s.jobs[8].due = due.next_down();
    assert_eq!(check_replay(&s, 8), 3);
    s.jobs[8].due = due;
    s.close = close.next_down();
    assert_eq!(check_replay(&s, 8), 0);
}

#[test]
fn replay_long_manifest_and_wide_ids() {
    let (mut s, ..) = crate::parse(&request(0));
    let v = 260;
    s.trucks.truncate(1);
    s.plan = vec![vec![vec![2, 3], (4..v).collect()]];
    s.new = vec![v];
    s.capacity = 300;
    s.close = 5000.;
    s.jobs.resize_with(v + 1, || crate::Request {
        x: 0.,
        y: 0.,
        release: 0.,
        open: 0.,
        due: 5000.,
        service: 0.3,
        demand: 1,
    });
    for job in &mut s.jobs {
        job.due = s.close;
    }
    let matrix = |scale: f64| {
        (0..=v)
            .map(|i| {
                (0..=v)
                    .map(|j| ((i * 13 + j * 31) % 97) as f64 / scale)
                    .collect()
            })
            .collect()
    };
    s.minutes = matrix(37.);
    s.distance = matrix(19.);
    assert_eq!(check_replay(&s, v), 258);

    // Two unencodable plans of the same length must not share stale labels.
    let m = crate::Model::new(&s, Instant::now() + Duration::from_secs(60));
    let mut plan = s.plan.clone();
    for _ in 0..2 {
        let base = [m.route(0, &plan[0]).unwrap()];
        let expected = crate::candidate::placement(&m, &mut plan, v, &base, 0.);
        let actual = m.slots(&mut plan, v);
        assert_eq!(actual.len(), expected.len());
        for (slot, reference) in actual.into_iter().zip(expected) {
            assert_eq!(bits((slot, slot.extra)), bits(reference));
        }
        plan[0][1].reverse();
    }
}
