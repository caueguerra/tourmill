//! The only native index exposed by this module is truck position.
use super::*;
use std::collections::HashMap;
use tourmill::dynamic as core;

/// Limits bound both the distance matrix and policy beam clones.
pub const MAX_JOBS: usize = 128;
/// Maximum dispatch fleet.
pub const MAX_TRUCKS: usize = 16;
/// A request already revealed to the caller.
#[derive(Clone, Debug)]
pub struct Request {
    pub stop: Stop,
    pub release: f64,
}
/// Committed action ending at `Truck::node` at `Truck::ready`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Lock {
    None,
    Travel,
    Service,
}
/// One projected truck. `trips[0]` is the live onboard suffix, possibly empty;
/// subsequent nonempty trips load at the depot. Endpoints are implicit.
#[derive(Clone, Debug)]
pub struct Truck {
    pub node: Id,
    pub ready: f64,
    pub lock: Lock,
    /// Physical inventory including canceled parcels until unload.
    pub onboard: Vec<Id>,
    pub trips: Vec<Vec<Id>>,
}
/// Caller-owned state after advancing actions and filtering effective cancellations.
/// Each job must be pending, new, canceled, or currently in service.
#[derive(Clone, Debug)]
pub struct Snapshot {
    pub now: f64,
    pub depot: (f64, f64),
    pub close: f64,
    pub reload: f64,
    pub capacity: usize,
    pub jobs: Vec<Request>,
    /// Stable array order is truck identity.
    pub trucks: Vec<Truck>,
    /// All still-promised unstarted deliveries, including live cargo.
    pub pending: Vec<Id>,
    /// Offers released exactly now.
    pub new: Vec<Id>,
    /// Effective cancellations, including any still physically aboard.
    pub canceled: Vec<Id>,
}
/// A single verified replacement forecast, not executed travel or day statistics.
#[derive(Debug, Clone)]
pub struct Decision {
    pub accepted: Vec<Id>,
    pub rejected: Vec<Id>,
    /// By truck, then trip; same convention as `Truck::trips`.
    pub plan: Vec<Vec<Vec<Id>>>,
    /// Current physical loads, in truck order.
    pub loads: Vec<usize>,
    /// Remaining travel from projected endpoints; excludes locked legs.
    pub distance: f64,
    /// Number of trucks in the snapshot (including idle).
    pub fleet: usize,
    pub elapsed: Duration,
}

struct Prepared {
    state: core::Snapshot,
    ids: Vec<Id>,
    pending: HashSet<usize>,
}
fn prepare(s: &Snapshot) -> Result<Prepared> {
    capacity(s.capacity)?;
    point(s.depot)?;
    require(
        time(s.now) && time(s.close) && time(s.reload) && s.now <= s.close,
        "invalid shift or reload",
    )?;
    require(
        s.jobs.len() <= MAX_JOBS && (1..=MAX_TRUCKS).contains(&s.trucks.len()),
        "expected <=128 jobs and 1..16 trucks",
    )?;
    let mut ids = vec![0];
    let mut index = HashMap::new();
    let mut jobs = vec![core::Request {
        x: s.depot.0,
        y: s.depot.1,
        release: 0.,
        open: 0.,
        due: s.close,
        service: 0.,
        demand: 0,
    }];
    for j in &s.jobs {
        let v = &j.stop;
        v.validate(s.capacity)?;
        require(
            time(j.release) && j.release <= s.now && j.release <= v.due,
            "unreleased job or release after deadline",
        )?;
        require(index.insert(v.id, ids.len()).is_none(), "duplicate job")?;
        ids.push(v.id);
        jobs.push(core::Request {
            x: v.xy.0,
            y: v.xy.1,
            release: j.release,
            open: v.ready,
            due: v.due,
            service: v.service,
            demand: v.demand,
        });
    }
    let lookup = |id: &Id| {
        index
            .get(id)
            .copied()
            .ok_or(Error::Invalid("unknown job or embedded depot"))
    };
    let map = |list: &[Id]| -> Result<Vec<usize>> {
        require(list.len() <= s.jobs.len(), "too many references")?;
        list.iter().map(lookup).collect()
    };
    let new = map(&s.new)?;
    let canceled = map(&s.canceled)?;
    let pending = map(&s.pending)?;
    let mut classified = HashSet::new();
    require(
        new.iter()
            .chain(&canceled)
            .chain(&pending)
            .all(|&i| classified.insert(i)),
        "duplicate or overlapping job states",
    )?;
    require(
        new.iter().all(|&i| jobs[i].release == s.now),
        "new release must equal now",
    )?;
    let mut trucks = vec![];
    let mut plan = vec![];
    let mut cargo = HashSet::new();
    let mut remaining = pending.len();
    for t in &s.trucks {
        let node = if t.node == 0 { 0 } else { lookup(&t.node)? };
        let onboard = map(&t.onboard)?;
        require(
            onboard
                .iter()
                .all(|&i| cargo.insert(i) && (pending.contains(&i) || canceled.contains(&i))),
            "duplicate or unowned cargo",
        )?;
        let load = onboard.iter().map(|&i| jobs[i].demand).sum::<usize>();
        require(load <= s.capacity, "physical overload")?;
        require(time(t.ready), "invalid ready time")?;
        // All parcels on this departure had to be released before loading.
        // Even a direct trip cannot reach a non-depot anchor sooner.
        if node != 0 {
            let loaded = onboard
                .iter()
                .copied()
                .chain([node])
                .map(|i| jobs[i].release)
                .fold(0., f64::max);
            let job = &jobs[node];
            let earliest = loaded + edge(s.depot, (job.x, job.y));
            let arrival_limit = if t.lock == Lock::Service {
                t.ready - job.service
            } else {
                t.ready
            };
            require(
                arrival_limit + EPS >= earliest,
                "anchor unreachable since release",
            )?;
        }
        let mut available = t.ready.max(s.now);
        let (lock, until) = match t.lock {
            Lock::None => {
                if node == 0 {
                    require(
                        onboard.is_empty() && t.ready <= s.now + s.reload + EPS,
                        "invalid depot cargo or turnaround",
                    )?;
                } else {
                    require(
                        t.ready <= s.now && onboard.contains(&node),
                        "invalid waiting anchor",
                    )?;
                }
                (0, 0.)
            }
            Lock::Travel => {
                require(t.ready > s.now && t.ready <= s.close, "invalid travel end")?;
                if node == 0 {
                    require(
                        onboard.iter().all(|i| canceled.contains(i)),
                        "live cargo on locked return",
                    )?;
                    available += s.reload;
                } else {
                    require(onboard.contains(&node), "travel target not onboard")?;
                }
                (1, t.ready)
            }
            Lock::Service => {
                let job = &jobs[node];
                let start = t.ready - job.service;
                require(
                    node != 0
                        && job.service > 0.
                        && classified.insert(node)
                        && t.ready > s.now
                        && start <= s.now + EPS
                        && start + EPS >= job.open.max(job.release)
                        && start <= job.due + EPS,
                    "invalid committed service",
                )?;
                (2, t.ready)
            }
        };
        require(
            !t.trips.is_empty() && t.trips.len() <= remaining + 1,
            "missing suffix or excessive trips",
        )?;
        let mut trips = vec![];
        for trip in &t.trips {
            remaining = remaining
                .checked_sub(trip.len())
                .ok_or(Error::Invalid("too many planned jobs"))?;
            trips.push(map(trip)?);
        }
        plan.push(trips);
        trucks.push(core::Truck {
            node,
            available,
            load,
            lock,
            until,
            onboard,
        });
    }
    require(classified.len() == s.jobs.len(), "unclassified job")?;
    let state = core::Snapshot {
        now: s.now,
        close: s.close,
        reload: s.reload,
        capacity: s.capacity,
        jobs,
        trucks,
        new,
        canceled,
        plan,
    };
    let p = Prepared {
        state,
        ids,
        pending: pending.into_iter().collect(),
    };
    p.replay(&p.state.plan, &[]).map_err(Error::Invalid)?;
    Ok(p)
}
impl Prepared {
    // Independent forward simulation, also guarding the native policy's base-route unwraps.
    fn replay(
        &self,
        plan: &core::Plan,
        accepted: &[usize],
    ) -> std::result::Result<f64, &'static str> {
        let s = &self.state;
        let mut left = self.pending.clone();
        left.extend(accepted);
        if plan.len() != s.trucks.len() {
            return Err("truck count changed");
        }
        let mut distance = 0.;
        for (t, trips) in s.trucks.iter().zip(plan) {
            let live: HashSet<_> = t
                .onboard
                .iter()
                .copied()
                .filter(|i| !s.canceled.contains(i))
                .collect();
            if trips.is_empty() || trips[0].iter().copied().collect::<HashSet<_>>() != live {
                return Err("illegal cargo transfer or pickup");
            }
            let mut clock = t.available;
            let mut prev = t.node;
            let xy = |i: usize| (s.jobs[i].x, s.jobs[i].y);
            for (k, trip) in trips.iter().enumerate() {
                if k == 0 && prev == 0 {
                    continue;
                }
                if k > 0 && trip.is_empty() {
                    return Err("empty depot trip");
                }
                let mut load = 0;
                for &i in trip {
                    if !left.remove(&i) {
                        return Err("unexpected or duplicate delivery");
                    }
                    let job = &s.jobs[i];
                    load += job.demand;
                    if load > s.capacity {
                        return Err("trip overload");
                    }
                    let travel = edge(xy(prev), xy(i));
                    distance += travel;
                    let start = (clock + travel).max(job.open);
                    if start > job.due + EPS {
                        return Err("late delivery");
                    }
                    clock = start + job.service;
                    prev = i;
                }
                let back = edge(xy(prev), xy(0));
                distance += back;
                clock += back;
                if clock > s.close + EPS {
                    return Err("late depot return");
                }
                clock += s.reload;
                prev = 0;
            }
        }
        if !left.is_empty() {
            return Err("missing delivery");
        }
        Ok(distance)
    }
    fn verify(&self, d: &core::Decision) -> Result<f64> {
        let mut offers: HashSet<_> = self.state.new.iter().copied().collect();
        if !d
            .accepted
            .iter()
            .chain(&d.rejected)
            .all(|i| offers.remove(i))
            || !offers.is_empty()
        {
            return Err(Error::Verification("invalid admission partition"));
        }
        self.replay(&d.plan, &d.accepted)
            .map_err(Error::Verification)
    }
}
/// Run the online policy once. A native deadline fallback is indistinguishable
/// from a legitimate reject-all decision. The caller commits and advances state.
pub fn decide(s: &Snapshot, seed: u64, budget_ms: u64) -> Result<Decision> {
    checked(|| {
        let start = Instant::now();
        let duration = wall(budget_ms)?;
        require(budget_ms > 8, "dispatch needs more than 8ms")?;
        let p = prepare(s)?;
        let d = core::solve(&p.state, seed, duration, false);
        let distance = p.verify(&d)?;
        let external = |trip: Vec<usize>| trip.into_iter().map(|i| p.ids[i]).collect::<Vec<_>>();
        Ok(Decision {
            accepted: external(d.accepted),
            rejected: external(d.rejected),
            plan: d
                .plan
                .into_iter()
                .map(|trips| trips.into_iter().map(external).collect())
                .collect(),
            loads: p.state.trucks.iter().map(|t| t.load).collect(),
            distance,
            fleet: s.trucks.len(),
            elapsed: start.elapsed(),
        })
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reject_corrupt_decisions() {
        let s = Snapshot {
            now: 1.,
            depot: (0., 0.),
            close: 10.,
            reload: 1.,
            capacity: 2,
            jobs: vec![Request {
                release: 1.,
                stop: Stop {
                    id: 99,
                    xy: (1., 0.),
                    ready: 1.,
                    due: 5.,
                    service: 1.,
                    demand: 1,
                },
            }],
            trucks: vec![Truck {
                node: 0,
                ready: 1.,
                lock: Lock::None,
                onboard: vec![],
                trips: vec![vec![]],
            }],
            pending: vec![],
            new: vec![99],
            canceled: vec![],
        };
        let p = prepare(&s).unwrap();
        let mut d = core::Decision {
            plan: vec![vec![vec![], vec![1]]],
            accepted: vec![1],
            rejected: vec![],
        };
        assert_eq!(p.verify(&d).unwrap(), 2.);
        d.rejected.push(1);
        assert!(p.verify(&d).is_err());
        d.rejected.clear();
        d.plan[0][1] = vec![usize::MAX];
        assert!(p.verify(&d).is_err());
        d.plan[0] = vec![vec![1]];
        assert!(p.verify(&d).is_err());
        d.plan[0] = vec![vec![]];
        assert!(p.verify(&d).is_err());
    }
}
