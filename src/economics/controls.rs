//! Frozen controls. The road policy sees no commercial inputs.
use super::*;

#[derive(Clone, Copy, Default)]
pub struct Offer {
    pub margin: i64,
    pub penalty: i64,
    pub must: bool,
    pub eligible: bool,
    pub fee: i64,
    pub expiry: f64,
    pub pickup: f64,
    pub start: f64,
    pub capacity: usize,
}
pub struct Market {
    pub km: i64,
    pub hour: i64,
    pub sunk: f64,
    pub churn: i64,
    pub cutoff: f64,
    pub slots: usize,
    pub offers: Vec<Offer>,
}
pub struct Answer {
    pub plan: Plan,
    pub internal: Trip,
    pub external: Trip,
    pub declined: Trip,
}
impl Market {
    pub fn feasible(&self, m: &Model, v: usize) -> bool {
        let o = self.offers[v];
        let j = &m.state.jobs[v];
        o.eligible
            && o.fee > 0
            && j.demand <= o.capacity
            && m.state.now <= o.expiry
            && m.state.now <= o.pickup
            && o.pickup <= self.cutoff
            && o.start + EPS >= (o.pickup + m.d[0][v]).max(j.open)
            && o.start <= j.due + EPS
            && o.start + j.service <= m.state.close + EPS
    }
    pub fn truck(&self, d: f64, end: f64) -> f64 {
        d * 0.3 * self.km as f64 + (end - self.sunk).max(0.) * self.hour as f64 / 60.
    }
}

pub fn fallback(m: &Model, market: &Market, plan: Plan, internal: Trip) -> Answer {
    let mut external = vec![];
    let mut declined = vec![];
    for must in [true, false] {
        for &v in &m.state.new {
            let o = market.offers[v];
            if internal.contains(&v) || o.must != must {
                continue;
            }
            if external.len() < market.slots
                && market.feasible(m, v)
                && (must || o.margin + o.penalty >= o.fee)
            {
                external.push(v);
            } else {
                assert!(!must, "no recourse");
                declined.push(v);
            }
        }
    }
    Answer {
        plan,
        internal,
        external,
        declined,
    }
}
pub fn road(m: &Model, market: &Market, seed: u64) -> Answer {
    let (plan, accepted) = candidate::choose(m, seed);
    fallback(m, market, plan, accepted)
}

pub fn myopic(m: &Model, market: &Market) -> Answer {
    let mut plan = m.state.plan.clone();
    let mut internal = vec![];
    let mut external = vec![];
    let mut declined = vec![];
    for must in [true, false] {
        for &v in &m.state.new {
            let o = market.offers[v];
            if o.must != must {
                continue;
            }
            let mut best = if must {
                f64::INFINITY
            } else {
                (o.margin + o.penalty) as f64
            };
            let mut outside = false;
            let mut selected = None;
            if external.len() < market.slots && market.feasible(m, v) && o.fee as f64 <= best {
                best = o.fee as f64;
                outside = true;
            }
            for slot in m.slots(&mut plan, v) {
                let (d, end) = m.route(slot.i, &plan[slot.i]).unwrap();
                let cost = market.truck(d + slot.extra, slot.finish) - market.truck(d, end);
                if cost <= best {
                    best = cost;
                    selected = Some(slot);
                }
            }
            if let Some(slot) = selected {
                slot.put(&mut plan, v);
                internal.push(v);
            } else if outside {
                external.push(v);
            } else {
                assert!(!must);
                declined.push(v);
            }
        }
    }
    Answer {
        plan,
        internal,
        external,
        declined,
    }
}
