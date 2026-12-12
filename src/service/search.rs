use super::*;

// A courier reservation expires this batch. Protect mandatory recourse,
// then allocate by realized value over declining, never by arrival ID.
fn book(m: &Model, q: &Market, plan: Plan, internal: Trip) -> Answer {
    let mut waiting: Trip = m
        .state
        .new
        .iter()
        .copied()
        .filter(|v| !internal.contains(v))
        .collect();
    waiting.sort_by_key(|&v| {
        let o = q.offers[v];
        std::cmp::Reverse((o.must, o.margin + o.penalty - o.fee))
    });
    let mut external = vec![];
    let mut declined = vec![];
    for v in waiting {
        let o = q.offers[v];
        if external.len() < q.slots && q.feasible(m, v) && (o.must || o.margin + o.penalty >= o.fee)
        {
            external.push(v);
        } else {
            assert!(!o.must);
            declined.push(v);
        }
    }
    Answer {
        plan,
        internal,
        external,
        declined,
    }
}

// Differences between suffixes: omit sunk receipts, invoices and mileage.
fn value(m: &Model, q: &Market, x: &Answer) -> [f64; 3] {
    let revenue = x
        .internal
        .iter()
        .chain(&x.external)
        .map(|&v| q.offers[v].margin)
        .sum::<i64>();
    let fees = x.external.iter().map(|&v| q.offers[v].fee).sum::<i64>();
    let penalties = x.declined.iter().map(|&v| q.offers[v].penalty).sum::<i64>();
    let mut cash = (revenue - fees - penalties) as f64;
    let mut wages = 0.;
    for (i, t) in x.plan.iter().enumerate() {
        let (d, end) = m.route(i, t).unwrap();
        cash -= q.truck(d, q.sunk);
        wages += q.truck(0., end);
    }
    [cash, wages, changes(m, &x.plan) as f64 * q.churn as f64]
}

// Positive savings in both uncertain expenses cannot mask negative base cash.
fn gain(m: &Model, q: &Market, a: &Answer, b: &Answer) -> f64 {
    if a.declined.len() > b.declined.len() {
        return f64::NEG_INFINITY;
    }
    worst_delta(value(m, q, a), value(m, q, b))
}

fn worst_delta([x, l, c]: [f64; 3], [y, k, d]: [f64; 3]) -> f64 {
    x - y - (l - k).max(0.) - (c - d).max(0.)
}

fn remove(plan: &Plan, v: usize) -> Plan {
    let mut p = plan.clone();
    if v == 0 {
        return p;
    }
    for t in &mut p {
        for k in (1..t.len()).rev() {
            t[k].retain(|&w| w != v);
            if t[k].is_empty() {
                t.remove(k);
            }
        }
    }
    p
}

pub(super) fn choose(m: &Model, q: &Market, seed: u64, recent: &Recent) -> Answer {
    debug_assert!(recent.declined <= recent.offered && recent.low_declined <= recent.low_offered);
    // Only the road construction is needed here; book the overflow once.
    let (plan, internal) = candidate::choose(m, seed);
    let mut best = book(m, q, plan, internal);
    let mut pending = m.state.new.clone();
    pending.sort_by_key(|&v| !best.external.contains(&v));
    for v in pending {
        if best.internal.contains(&v) {
            continue;
        }
        let mut winner = None;
        let mut top = EPS;
        for &u in best.internal.iter().chain([0].iter()) {
            let mut t = remove(&best.plan, u);
            for slot in m.slots(&mut t, v) {
                let mut p = t.clone();
                slot.put(&mut p, v);
                let mut inside: Trip = best.internal.iter().copied().filter(|&w| w != u).collect();
                inside.push(v);
                let trial = book(m, q, p, inside);
                if u != 0 && trial.declined.contains(&u) && q.feasible(m, u) {
                    continue;
                }
                let score = gain(m, q, &trial, &best);
                if score > top {
                    winner = Some(trial);
                    top = score;
                }
            }
        }
        if let Some(x) = winner {
            best = x;
        }
    }
    for v in best.internal.clone() {
        let mut t = remove(&best.plan, v);
        for s in m.slots(&mut t, v) {
            if s.finish > m.route(s.i, &best.plan[s.i]).unwrap().1 + EPS {
                continue;
            }
            let mut p = t.clone();
            s.put(&mut p, v);
            let x = book(m, q, p, best.internal.clone());
            if gain(m, q, &x, &best) > EPS {
                best = x;
            }
        }
    }
    let other = economic::choose(m, q, seed);
    if gain(m, q, &other, &best) > EPS {
        best = other;
    }
    reorder(m, q, best)
}

// Reorder a single stop within its manifest. Keep the locked leg fixed,
// never transfer onboard freight, and protect the projected return time.
fn reorder(m: &Model, q: &Market, best: Answer) -> Answer {
    let mut top = EPS;
    let mut pick = None;
    for (i, t) in best.plan.iter().enumerate() {
        let latest = m.route(i, t).unwrap().1;
        for (k, r) in t.iter().enumerate() {
            for j in 0..r.len() {
                for l in 0..r.len() {
                    if j == l {
                        continue;
                    }
                    let mut p = best.plan.clone();
                    let v = p[i][k].remove(j);
                    p[i][k].insert(l, v);
                    let Some((_, end)) = m.route(i, &p[i]) else {
                        continue;
                    };
                    if end > latest + EPS {
                        continue;
                    }
                    let x = book(m, q, p, best.internal.clone());
                    let score = gain(m, q, &x, &best);
                    if score > top {
                        top = score;
                        pick = Some(x);
                    }
                }
            }
        }
    }
    pick.unwrap_or(best)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn projected_delta_is_the_worst_of_the_four_differences() {
        for x in [-50., 0., 50.] {
            for l in [0., 120., 260.] {
                for c in [0., 40., 130.] {
                    let expected = [x, x - l + 120., x - c + 40., x - l + 120. - c + 40.]
                        .into_iter()
                        .fold(f64::INFINITY, f64::min);
                    assert_eq!(worst_delta([x, l, c], [0., 120., 40.]), expected);
                }
            }
        }
    }

    #[test]
    fn remove_does_not_touch_onboard_or_the_input() {
        let plan = vec![vec![vec![2], vec![3], vec![4, 5]]];
        assert_eq!(remove(&plan, 0), plan);
        assert_eq!(remove(&plan, 2), plan);
        assert_eq!(remove(&plan, 3), vec![vec![vec![2], vec![4, 5]]]);
        assert_eq!(remove(&plan, 4), vec![vec![vec![2], vec![3], vec![5]]]);
    }
}
