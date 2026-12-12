//! Online delivery dispatch. Plans contain a locked-cargo suffix followed by depot trips.
use std::time::{Duration, Instant};
pub type Trip = Vec<usize>;
pub type Plan = Vec<Vec<Trip>>;
pub struct Request {
    pub x: f64,
    pub y: f64,
    pub release: f64,
    pub open: f64,
    pub due: f64,
    pub service: f64,
    pub demand: usize,
}
pub struct Truck {
    pub node: usize,
    pub available: f64,
    pub load: usize,
    pub lock: usize,
    pub until: f64,
    pub onboard: Trip,
}
pub struct Snapshot {
    pub now: f64,
    pub close: f64,
    pub reload: f64,
    pub capacity: usize,
    pub jobs: Vec<Request>,
    pub trucks: Vec<Truck>,
    pub new: Trip,
    pub canceled: Trip,
    pub plan: Plan,
}
pub struct Decision {
    pub plan: Plan,
    pub accepted: Trip,
    pub rejected: Trip,
}
const EPS: f64 = 1e-9;
struct Model<'a> {
    state: &'a Snapshot,
    d: Vec<Vec<f64>>,
    end: Instant,
}
impl<'a> Model<'a> {
    fn new(state: &'a Snapshot, end: Instant) -> Self {
        let d = state
            .jobs
            .iter()
            .map(|a| {
                state
                    .jobs
                    .iter()
                    .map(|b| (a.x - b.x).hypot(a.y - b.y))
                    .collect()
            })
            .collect();
        Self { state, d, end }
    }
    fn done(&self) -> bool {
        Instant::now() >= self.end
    }
    // Return distance from projected lock endpoint and return time. No new
    // manifests may be inserted into the current (index zero) trip.
    fn route(&self, i: usize, trips: &[Trip]) -> Option<(f64, f64)> {
        let truck = &self.state.trucks[i];
        let mut last = truck.node;
        let mut time = truck.available;
        let mut cost = 0.;
        for (k, r) in trips.iter().enumerate() {
            if k == 0 && last == 0 {
                if !r.is_empty() {
                    return None;
                }
                continue;
            }
            if k > 0 && r.is_empty() {
                return None;
            }
            if k > 0
                && r.iter().map(|&v| self.state.jobs[v].demand).sum::<usize>() > self.state.capacity
            {
                return None;
            }
            for &v in r {
                let job = &self.state.jobs[v];
                let edge = self.d[last][v];
                cost += edge;
                time = (time + edge).max(job.open);
                if time > job.due + EPS {
                    return None;
                }
                time += job.service;
                last = v;
            }
            time += self.d[last][0];
            cost += self.d[last][0];
            last = 0;
            if time > self.state.close + EPS {
                return None;
            }
            if k + 1 < trips.len() {
                time += self.state.reload;
            }
        }
        Some((cost, time))
    }
    fn slots(&self, plan: &mut Plan, v: usize) -> Vec<Slot> {
        let mut result = vec![];
        for (i, trips) in plan.iter_mut().enumerate() {
            let (base, _) = self.route(i, trips).unwrap();
            for k in 1..=trips.len() {
                let fresh = k == trips.len();
                if fresh {
                    trips.push(vec![]);
                }
                for j in 0..=trips[k].len() {
                    trips[k].insert(j, v);
                    if let Some((cost, finish)) = self.route(i, trips) {
                        result.push(Slot {
                            extra: cost - base,
                            finish,
                            i,
                            k,
                            j,
                        });
                    }
                    trips[k].remove(j);
                }
                if fresh {
                    trips.pop();
                }
            }
        }
        result.sort_by(|a, b| {
            a.extra
                .total_cmp(&b.extra)
                .then(a.finish.total_cmp(&b.finish))
        });
        result
    }
}
#[derive(Clone, Copy)]
struct Slot {
    extra: f64,
    finish: f64,
    i: usize,
    k: usize,
    j: usize,
}
impl Slot {
    fn put(self, plan: &mut Plan, v: usize) {
        let r = &mut plan[self.i];
        if self.k == r.len() {
            r.push(vec![]);
        }
        r[self.k].insert(self.j, v);
    }
}
fn admit(m: &Model, plan: &mut Plan, order: &[usize]) -> Trip {
    let mut accepted = vec![];
    for &v in order {
        if m.done() {
            break;
        }
        if let Some(slot) = m.slots(plan, v).first() {
            slot.put(plan, v);
            accepted.push(v);
        }
    }
    accepted
}
fn cost(m: &Model, plan: &Plan) -> f64 {
    plan.iter()
        .enumerate()
        .map(|(i, t)| {
            let (d, end) = m.route(i, t).unwrap();
            d + 0.005 * (end - m.state.now).powi(2)
        })
        .sum()
}
fn changes(m: &Model, plan: &Plan) -> usize {
    let mut old = vec![None; m.d.len()];
    for (i, trips) in m.state.plan.iter().enumerate() {
        let mut next = 0;
        for &v in trips.iter().flatten().rev() {
            old[v] = Some((i, next));
            next = v;
        }
    }
    let mut result = 0;
    for (i, trips) in plan.iter().enumerate() {
        let mut next = 0;
        for &v in trips.iter().flatten().rev() {
            if let Some(pair) = old[v] {
                result += usize::from(pair != (i, next));
                next = v;
            }
        }
    }
    result
}
fn policy(m: &Model, seed: u64) -> (Plan, Trip) {
    let mut plan = m.state.plan.clone();
    let mut pending = m.state.new.clone();
    let mut accepted = vec![];
    while !pending.is_empty() && !m.done() {
        let mut pick = None;
        for (k, &v) in pending.iter().enumerate() {
            let options = m.slots(&mut plan, v);
            if let Some(&slot) = options.first() {
                let second = options
                    .iter()
                    .find(|x| x.i != slot.i)
                    .map_or(1000., |x| x.extra);
                let rank = slot.extra - second;
                if pick.is_none_or(|(c, _, _)| rank < c) {
                    pick = Some((rank, k, slot));
                }
            }
        }
        let Some((_, k, slot)) = pick else {
            break;
        };
        let v = pending.remove(k);
        slot.put(&mut plan, v);
        accepted.push(v);
    }
    let mut random = seed.max(1);
    for _ in 0..64 {
        if m.done() {
            break;
        }
        let mut trial = m.state.plan.clone();
        let mut order = m.state.new.clone();
        for k in 1..order.len() {
            random ^= random << 13;
            random ^= random >> 7;
            random ^= random << 17;
            order.swap(k, random as usize % (k + 1));
        }
        let jobs = admit(m, &mut trial, &order);
        if jobs.len() > accepted.len()
            || (jobs.len() == accepted.len() && cost(m, &trial) < cost(m, &plan) - EPS)
        {
            plan = trial;
            accepted = jobs;
        }
    }
    // Beam assignment admits or skips each request under immutable old routes.
    let mut order = m.state.new.clone();
    order.sort_by(|&a, &b| {
        let slack = |v: usize| m.state.jobs[v].due - m.d[0][v];
        slack(a).total_cmp(&slack(b))
    });
    let mut beam = vec![(m.state.plan.clone(), Vec::<usize>::new())];
    for (step, &v) in order.iter().enumerate() {
        if m.done() {
            break;
        }
        let mut children = vec![];
        for (mut parent, jobs) in beam {
            let mut seen = vec![false; plan.len()];
            for slot in m.slots(&mut parent, v) {
                if seen[slot.i] {
                    continue;
                }
                seen[slot.i] = true;
                let mut alt = parent.clone();
                slot.put(&mut alt, v);
                let mut set = jobs.clone();
                set.push(v);
                children.push((cost(m, &alt), alt, set));
            }
            if jobs.len() + order.len() - step > accepted.len() {
                children.push((cost(m, &parent), parent, jobs));
            }
        }
        children.sort_by(|a, b| b.2.len().cmp(&a.2.len()).then(a.0.total_cmp(&b.0)));
        beam = children
            .into_iter()
            .take(20)
            .map(|(_, t, a)| (t, a))
            .collect();
    }
    for (alt, a) in beam {
        if a.len() > accepted.len()
            || (a.len() == accepted.len() && cost(m, &alt) + EPS < cost(m, &plan))
        {
            plan = alt;
            accepted = a;
        }
    }
    // Try one displaced unladen customer. Never touch cargo already in transit.
    for &v in &m.state.new {
        if accepted.contains(&v) || m.done() {
            continue;
        }
        let mut best = None;
        for i in 0..plan.len() {
            for k in 1..plan[i].len() {
                for j in 0..plan[i][k].len() {
                    if m.done() {
                        break;
                    }
                    let mut tmp = plan.clone();
                    let w = tmp[i][k].remove(j);
                    if tmp[i][k].is_empty() {
                        tmp[i].remove(k);
                    }
                    for slot in m.slots(&mut tmp, v).into_iter().take(5) {
                        let mut trial = tmp.clone();
                        slot.put(&mut trial, v);
                        if let Some(pos) = m.slots(&mut trial, w).first() {
                            pos.put(&mut trial, w);
                            let price = cost(m, &trial);
                            if best.as_ref().is_none_or(|(p, _)| price < *p) {
                                best = Some((price, trial));
                            }
                        }
                    }
                }
            }
        }
        if let Some((_, t)) = best {
            plan = t;
            accepted.push(v);
        }
    }
    // Restore any old truck assignment that contributes no extra admissions.
    let (mut alt, extra) = replan(m, seed);
    if extra.len() > accepted.len()
        || (extra.len() == accepted.len() && cost(m, &alt) + 12.0 < cost(m, &plan))
    {
        for (i, trips) in alt.iter_mut().enumerate() {
            let mut restored = trips.clone();
            restored[0].clone_from(&m.state.plan[i][0]);
            if m.route(i, &restored).is_some() {
                *trips = restored;
            }
        }
        plan = alt;
        accepted = extra;
    }
    // Release small groups of unloaded requests near a new stop. Rebuild
    // mandatory freight first and never publish a partial reconstruction.
    // Simulate a small distribution of future depot opportunities using
    // only requests already observed. Value uncommitted return options.
    let known: Vec<_> = m
        .state
        .jobs
        .iter()
        .enumerate()
        .filter(|(_, j)| j.release > 0.)
        .collect();
    // The minimum release time and the forecast only need one route pass.
    let price = |p: &Plan| {
        let mut ends = Vec::with_capacity(p.len());
        let mut drive = 0.;
        let mut earliest = f64::INFINITY;
        for (i, t) in p.iter().enumerate() {
            let (d, end) = m.route(i, t).unwrap();
            drive += d + 0.005 * (end - m.state.now).powi(2);
            earliest = earliest.min(end);
            ends.push(end);
        }
        let mut reachable = 0;
        for &(idx, j) in known.iter().rev().take(16) {
            let horizon = j.due - j.release;
            let when = m.state.now + 30.;
            let choices = ends
                .iter()
                .filter(|&&end| end.max(when) + m.d[0][idx] <= when + horizon)
                .count();
            reachable += choices.min(2);
        }
        drive + 2. * changes(m, p) as f64 + 2. * (earliest - m.state.now) - reachable as f64
    };
    let mut incumbent_price = price(&plan);
    for _ in 0..96 {
        if m.done() || m.state.new.is_empty() {
            break;
        }
        random ^= random << 13;
        random ^= random >> 7;
        random ^= random << 17;
        let anchor = m.state.new[random as usize % m.state.new.len()];
        let mut trial = plan.clone();
        let mut left: Trip = trial
            .iter()
            .flat_map(|r| r[1..].iter().flatten().copied())
            .collect();
        left.sort_by(|&a, &b| m.d[anchor][a].total_cmp(&m.d[anchor][b]));
        left.truncate(2 + (random >> 16) as usize % 7);
        for trips in &mut trial {
            for r in &mut trips[1..] {
                r.retain(|x| !left.contains(x));
            }
            let mut k = 1;
            while k < trips.len() {
                if trips[k].is_empty() {
                    trips.remove(k);
                } else {
                    k += 1;
                }
            }
        }
        left.retain(|x| !m.state.new.contains(x));
        for k in 1..left.len() {
            random ^= random << 13;
            random ^= random >> 7;
            random ^= random << 17;
            left.swap(k, random as usize % (k + 1));
        }
        if admit(m, &mut trial, &left).len() != left.len() {
            continue;
        }
        let mut jobs: Trip = trial
            .iter()
            .flatten()
            .flatten()
            .copied()
            .filter(|x| m.state.new.contains(x))
            .collect();
        let mut todo: Trip = m
            .state
            .new
            .iter()
            .copied()
            .filter(|x| !jobs.contains(x))
            .collect();
        for k in 1..todo.len() {
            random ^= random << 13;
            random ^= random >> 7;
            random ^= random << 17;
            todo.swap(k, random as usize % (k + 1));
        }
        jobs.extend(admit(m, &mut trial, &todo));
        if jobs.len() < accepted.len() {
            continue;
        }
        let candidate_price = price(&trial);
        if jobs.len() > accepted.len() || candidate_price + EPS < incumbent_price {
            incumbent_price = candidate_price;
            plan = trial;
            accepted = jobs;
        }
    }
    // A queued manifest can still absorb another pickup; an immediate
    // departure cannot. Never defer the admission decision itself.
    let mut locked = cost(m, &plan);
    for &v in &accepted {
        if m.done() {
            break;
        }
        let mut trial = plan.clone();
        let mut ready = false;
        for (i, t) in trial.iter_mut().enumerate() {
            if t.len() > 1
                && t[1].contains(&v)
                && m.state.trucks[i].available <= m.state.now + EPS
                && m.state.trucks[i].node == 0
            {
                t[1].retain(|&x| x != v);
                if t[1].is_empty() {
                    t.remove(1);
                }
                ready = true;
                break;
            }
        }
        if !ready {
            continue;
        }
        for slot in m.slots(&mut trial, v) {
            if slot.k == 1
                && m.state.trucks[slot.i].node == 0
                && m.state.trucks[slot.i].available <= m.state.now + EPS
            {
                continue;
            }
            let mut t = trial.clone();
            slot.put(&mut t, v);
            let price = cost(m, &t);
            if price < locked + 4. {
                locked = price;
                plan = t;
                break;
            }
        }
    }
    // A speculative last admission that consumes more than one complete
    // typical round trip may cost multiple future jobs. Never drop old jobs.
    if m.state.close - m.state.now > 120. {
        let mut avoid = None;
        for (i, trips) in plan.iter().enumerate() {
            for k in 1..trips.len() {
                if trips[k].len() != 1 || !accepted.contains(&trips[k][0]) {
                    continue;
                }
                let v = trips[k][0];
                let mut t = trips.clone();
                t.remove(k);
                let loss = m.route(i, trips).unwrap().1 - m.route(i, &t).unwrap().1;
                let radius = m.d[0][v];
                let isolated = m
                    .state
                    .jobs
                    .iter()
                    .enumerate()
                    .skip(1)
                    .filter(|(u, x)| *u != v && x.release > 0. && m.d[v][*u] < radius * 0.4)
                    .count()
                    <= 1;
                if (loss > 80. || (isolated && loss > 60.))
                    && avoid.is_none_or(|(c, _, _, _)| loss > c)
                {
                    avoid = Some((loss, i, k, v));
                }
            }
        }
        if let Some((_, i, k, v)) = avoid {
            plan[i].remove(k);
            accepted.retain(|&u| u != v);
        }
    }
    (plan, accepted)
}

// Rebuild every unladen trip and reorder the onboard suffix on its original
// truck. Mandatory work is placed first. Fall back to the previous suffix
// if no complete reconstruction can be made.
fn replan(m: &Model, seed: u64) -> (Plan, Trip) {
    let mut best = None;
    let mut random = seed.max(1);
    for round in 0..32 {
        if m.done() {
            break;
        }
        let mut plan = vec![vec![vec![]]; m.state.trucks.len()];
        let mut old = vec![];
        for (i, trips) in m.state.plan.iter().enumerate() {
            let mut cargo = trips[0].clone();
            cargo.sort_by(|&a, &b| m.state.jobs[a].due.total_cmp(&m.state.jobs[b].due));
            for v in cargo {
                let mut slot = None;
                for k in 0..=plan[i][0].len() {
                    plan[i][0].insert(k, v);
                    if let Some((cost, _)) = m.route(i, &plan[i]) {
                        if slot.is_none_or(|(c, _)| cost < c) {
                            slot = Some((cost, k));
                        }
                    }
                    plan[i][0].remove(k);
                }
                if let Some((_, k)) = slot {
                    plan[i][0].insert(k, v);
                } else {
                    plan[i][0].clone_from(&trips[0]);
                    break;
                }
            }
            old.extend(trips[1..].iter().flatten().copied());
        }
        let mut new = m.state.new.clone();
        for order in [&mut old, &mut new] {
            if round == 0 {
                order.sort_by(|&a, &b| m.state.jobs[a].due.total_cmp(&m.state.jobs[b].due));
            } else {
                for i in 1..order.len() {
                    random ^= random << 13;
                    random ^= random >> 7;
                    random ^= random << 17;
                    order.swap(i, random as usize % (i + 1));
                }
            }
        }
        if admit(m, &mut plan, &old).len() != old.len() {
            continue;
        }
        let a = admit(m, &mut plan, &new);
        let cost = plan
            .iter()
            .enumerate()
            .map(|(i, t)| m.route(i, t).unwrap().0)
            .sum::<f64>();
        if best
            .as_ref()
            .is_none_or(|(n, c, _, _)| a.len() > *n || (a.len() == *n && cost < *c))
        {
            best = Some((a.len(), cost, plan, a));
        }
    }
    if let Some((_, _, p, a)) = best {
        (p, a)
    } else {
        let mut fallback = m.state.plan.clone();
        let a = admit(m, &mut fallback, &m.state.new);
        (fallback, a)
    }
}

pub fn solve(state: &Snapshot, seed: u64, budget: Duration, control: bool) -> Decision {
    let start = Instant::now();
    let m = Model::new(
        state,
        start + budget.saturating_sub(Duration::from_millis(8)),
    );
    let (plan, accepted) = if control {
        replan(&m, seed)
    } else {
        policy(&m, seed)
    };
    // A deadline or failed consistency check must never expose partial work.
    // Revert the whole batch to its prevalidated, cancellation-filtered plan.
    let mut expected: Trip = state.plan.iter().flatten().flatten().copied().collect();
    expected.extend(&accepted);
    expected.sort_unstable();
    let mut actual: Trip = plan.iter().flatten().flatten().copied().collect();
    actual.sort_unstable();
    let complete = actual == expected
        && plan.len() == state.trucks.len()
        && plan.iter().enumerate().all(|(i, trips)| {
            if trips.is_empty() || m.route(i, trips).is_none() {
                return false;
            }
            let mut cargo = state.plan[i][0].clone();
            cargo.sort_unstable();
            let mut assigned = trips[0].clone();
            assigned.sort_unstable();
            cargo == assigned
        });
    if !complete || m.done() {
        return Decision {
            plan: state.plan.clone(),
            accepted: vec![],
            rejected: state.new.clone(),
        };
    }
    let rejected = state
        .new
        .iter()
        .copied()
        .filter(|v| !accepted.contains(v))
        .collect();
    Decision {
        plan,
        accepted,
        rejected,
    }
}
