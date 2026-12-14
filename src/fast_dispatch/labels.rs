//! Insertion labels for an immutable driver schedule. Each cut is one
//! directed edge of a future trip, including its return to the depot.
use super::{Model, Rank, Slot, SlotCache, Trip, EPS};
use std::cell::RefCell;

struct Cut {
    trip: usize,
    position: usize,
    from: usize,
    to: usize,
    room: usize,
    // Forward: exact departure after the unchanged prefix, including reloads.
    depart: f64,
    distance: f64,
    // Backward: an upper bound on feasible arrival at `to`.
    latest: f64,
}

#[derive(Default)]
struct Labels {
    key: Option<u128>,
    // Keep exact IDs and trip boundaries when they do not fit a compact key.
    wide: Vec<Trip>,
    cuts: Vec<Cut>,
    distance: f64,
    finish: f64,
    next_departure: f64,
}

// One reusable label set per driver, independent of inserted job and weight.
pub(super) struct Cache(Vec<RefCell<Labels>>);

impl Cache {
    pub(super) fn new(fleet: usize) -> Self {
        Self((0..fleet).map(|_| RefCell::default()).collect())
    }
}

// Reverse one rounded addition conservatively. If fl(t + dt) <= limit,
// then t <= next_up(limit) - dt in real arithmetic. Round the subtraction
// outward as well. Near the boundary the forward check makes the decision.
fn before(limit: f64, dt: f64) -> f64 {
    (limit.next_up() - dt).next_up()
}

impl Labels {
    fn rebuild(&mut self, m: &Model, i: usize, trips: &[Trip]) {
        self.cuts.clear();
        let state = m.state;
        // The on-board suffix can never take an insertion. When already at
        // the depot the caller's availability includes any committed reload.
        let (mut distance, mut time) = m.route(i, &trips[..1]).unwrap();
        let mut depart = if state.trucks[i].node == 0 {
            time
        } else {
            time + state.reload
        };
        for (trip, stops) in trips.iter().enumerate().skip(1) {
            let load: usize = stops.iter().map(|&u| state.jobs[u].demand).sum();
            assert!(!stops.is_empty() && load <= state.capacity);
            let mut from = 0;
            for (position, to) in stops.iter().copied().chain([0]).enumerate() {
                self.cuts.push(Cut {
                    trip,
                    position,
                    from,
                    to,
                    room: state.capacity - load,
                    depart,
                    distance,
                    latest: 0.,
                });
                distance += state.distance[from][to];
                time = depart + m.d[from][to];
                if to == 0 {
                    assert!(time <= state.close + EPS);
                    depart = time + state.reload;
                } else {
                    let job = &state.jobs[to];
                    time = time.max(job.open);
                    assert!(time <= job.due + EPS);
                    time += job.service;
                    depart = time;
                }
                from = to;
            }
        }
        self.distance = distance;
        self.finish = time;
        self.next_departure = depart;

        // The last return needs no reload. Earlier returns must also leave
        // enough time to reload and satisfy every downstream service window.
        let close = state.close + EPS;
        let mut latest_departure = f64::INFINITY;
        for cut in self.cuts.iter_mut().rev() {
            cut.latest = if cut.to == 0 {
                close.min(before(latest_departure, state.reload))
            } else {
                let job = &state.jobs[cut.to];
                (job.due + EPS).min(before(latest_departure, job.service))
            };
            latest_departure = before(cut.latest, m.d[cut.from][cut.to]);
        }
    }
}

impl Model<'_> {
    /// Visit exactly the legal placements in trip/position order. Never edit
    /// the input. The second callback argument is the unmodified finish time.
    pub(super) fn visit_slots(
        &self,
        i: usize,
        trips: &[Trip],
        v: usize,
        mut emit: impl FnMut(Slot, f64),
    ) {
        let state = self.state;
        let job = &state.jobs[v];
        if job.demand > state.capacity {
            return;
        }
        let mut labels = self.labels.0[i].borrow_mut();
        let key = SlotCache::key(Rank::Distance, i, 0, trips);
        if labels.key != key || (key.is_none() && labels.wide != trips) {
            labels.rebuild(self, i, trips);
            if key.is_none() {
                trips.clone_into(&mut labels.wide);
            }
            labels.key = key;
        }
        let labels = &*labels;
        'cut: for (index, cut) in labels.cuts.iter().enumerate() {
            if job.demand > cut.room {
                continue;
            }
            let start = (cut.depart + self.d[cut.from][v]).max(job.open);
            if start > job.due + EPS {
                continue;
            }
            let mut time = start + job.service + self.d[v][cut.to];
            if time > cut.latest {
                continue;
            }
            let mut distance =
                cut.distance + state.distance[cut.from][v] + state.distance[v][cut.to];
            // Replaying only the surviving suffix preserves the exact addition
            // order. A regrouped distance delta can flip stable ordering ties.
            for edge in &labels.cuts[index + 1..] {
                if edge.from == 0 {
                    if time > state.close + EPS {
                        continue 'cut;
                    }
                    time += state.reload;
                } else {
                    let next = &state.jobs[edge.from];
                    time = time.max(next.open);
                    if time > next.due + EPS {
                        continue 'cut;
                    }
                    time += next.service;
                }
                time += self.d[edge.from][edge.to];
                distance += state.distance[edge.from][edge.to];
            }
            if time <= state.close + EPS {
                emit(
                    Slot {
                        i,
                        k: cut.trip,
                        j: cut.position,
                        extra: distance - labels.distance,
                        finish: time,
                    },
                    labels.finish,
                );
            }
        }
        let start = (labels.next_departure + self.d[0][v]).max(job.open);
        let finish = start + job.service + self.d[v][0];
        if start <= job.due + EPS && finish <= state.close + EPS {
            let distance = labels.distance + state.distance[0][v] + state.distance[v][0];
            emit(
                Slot {
                    i,
                    k: trips.len(),
                    j: 0,
                    extra: distance - labels.distance,
                    finish,
                },
                labels.finish,
            );
        }
    }
}
