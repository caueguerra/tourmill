use super::*;

// Value only differences between possible suffixes. Previously earned margins
// and invoices are sunk. No credit for the cost of an unused quote.
fn value(m: &Model, q: &Market, x: &Answer) -> f64 {
    let revenue: i64 = x
        .internal
        .iter()
        .chain(&x.external)
        .map(|&v| q.offers[v].margin)
        .sum();
    let fees: i64 = x.external.iter().map(|&v| q.offers[v].fee).sum();
    let penalties: i64 = x.declined.iter().map(|&v| q.offers[v].penalty).sum();
    let trucks = x
        .plan
        .iter()
        .enumerate()
        .map(|(i, t)| {
            let (d, end) = m.route(i, t).unwrap();
            let horizon = (q.sunk - m.state.now).max(1.);
            let busy = (end.min(q.sunk) - m.state.now).max(0.);
            q.truck(d, end) + q.hour as f64 / 60. * busy * busy / (2. * horizon)
        })
        .sum::<f64>();
    (revenue - fees - penalties - q.churn * changes(m, &x.plan) as i64) as f64 - trucks
}

fn finish(m: &Model, q: &Market, plan: Plan, internal: Trip) -> Answer {
    let mut pending: Trip = m
        .state
        .new
        .iter()
        .copied()
        .filter(|v| !internal.contains(v))
        .collect();
    pending.sort_by_key(|&v| {
        let o = q.offers[v];
        std::cmp::Reverse((o.must, o.margin + o.penalty - o.fee))
    });
    let mut external = vec![];
    let mut declined = vec![];
    for v in pending {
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

fn remove(plan: &mut Plan, v: usize) {
    for t in plan {
        for k in (1..t.len()).rev() {
            t[k].retain(|&u| u != v);
            if t[k].is_empty() {
                t.remove(k);
            }
        }
    }
}

fn regret(m: &Model, q: &Market) -> Answer {
    let mut plan = m.state.plan.clone();
    let mut accepted = vec![];
    loop {
        let mut pick = None;
        let mut priority = f64::NEG_INFINITY;
        for &v in &m.state.new {
            if accepted.contains(&v) {
                continue;
            }
            let o = q.offers[v];
            let mut cap = if o.must {
                f64::INFINITY
            } else {
                (o.margin + o.penalty) as f64
            };
            if q.feasible(m, v) {
                let mut rivals: Vec<_> = m
                    .state
                    .new
                    .iter()
                    .copied()
                    .filter(|&w| w != v && !accepted.contains(&w) && q.feasible(m, w))
                    .map(|w| {
                        let r = q.offers[w];
                        if r.must {
                            i64::MAX
                        } else {
                            r.margin + r.penalty - r.fee
                        }
                    })
                    .collect();
                rivals.sort_unstable_by(|a, b| b.cmp(a));
                let shadow = rivals.get(q.slots - 1).copied().unwrap_or(0).max(0);
                cap = cap.min(o.fee as f64 + shadow as f64);
            }
            let mut choices: Vec<_> = m
                .slots(&mut plan, v)
                .into_iter()
                .map(|s| {
                    let (d, end) = m.route(s.i, &plan[s.i]).unwrap();
                    (q.truck(d + s.extra, s.finish) - q.truck(d, end), s)
                })
                .collect();
            choices.sort_by(|a, b| a.0.total_cmp(&b.0));
            if let Some(&(cost, s)) = choices.first() {
                let alt = choices
                    .iter()
                    .find(|(_, t)| t.i != s.i)
                    .map_or(cap, |x| cap.min(x.0));
                if alt - cost > priority {
                    priority = alt - cost;
                    pick = Some((v, s));
                }
            }
        }
        let Some((v, s)) = pick else {
            break;
        };
        s.put(&mut plan, v);
        accepted.push(v);
    }
    finish(m, q, plan, accepted)
}

fn combine(m: &Model, q: &Market, a: Answer, b: Answer) -> Answer {
    let mut top = value(m, q, &a).max(value(m, q, &b));
    let mut hybrid = None;
    let diff: Vec<_> = (0..a.plan.len())
        .filter(|&i| a.plan[i] != b.plan[i])
        .collect();
    if diff.len() <= 8 {
        for mask in 1..(1 << diff.len()) - 1 {
            let mut plan = a.plan.clone();
            for (bit, &i) in diff.iter().enumerate() {
                if mask & (1 << bit) != 0 {
                    plan[i].clone_from(&b.plan[i]);
                }
            }
            let mut seen = vec![false; m.d.len()];
            if plan
                .iter()
                .flatten()
                .flatten()
                .any(|&v| std::mem::replace(&mut seen[v], true))
            {
                continue;
            }
            if m.state.plan.iter().flatten().flatten().any(|&v| !seen[v]) {
                continue;
            }
            let inside = m.state.new.iter().copied().filter(|&v| seen[v]).collect();
            let x = rescue(m, q, finish(m, q, plan, inside));
            let score = value(m, q, &x);
            if score > top + EPS {
                top = score;
                hybrid = Some(x);
            }
        }
    }
    if let Some(x) = hybrid {
        x
    } else if value(m, q, &b) > value(m, q, &a) + EPS {
        b
    } else {
        a
    }
}

pub(super) fn choose(m: &Model, q: &Market, seed: u64) -> Answer {
    let a = rescue(m, q, improve(m, q, road(m, q, seed)));
    let b = rescue(m, q, improve(m, q, myopic(m, q)));
    let c = rescue(m, q, improve(m, q, regret(m, q)));
    let best = combine(m, q, combine(m, q, a, b), c);
    let base = &best.plan;
    let slots: Vec<_> = base
        .iter()
        .enumerate()
        .flat_map(|(i, t)| {
            t.iter()
                .enumerate()
                .skip(1)
                .flat_map(move |(k, r)| (0..r.len()).map(move |j| (i, k, j)))
        })
        .collect();
    let mut gain = value(m, q, &best);
    let mut winner = None;
    for (n, &(i, k, j)) in slots.iter().enumerate() {
        for &(a, b, c) in &slots[n + 1..] {
            let mut p = base.clone();
            p[i][k][j] = base[a][b][c];
            p[a][b][c] = base[i][k][j];
            if m.route(i, &p[i]).is_none() || m.route(a, &p[a]).is_none() {
                continue;
            }
            let x = finish(m, q, p, best.internal.clone());
            let score = value(m, q, &x);
            if score > gain + EPS {
                gain = score;
                winner = Some(x);
            }
        }
    }
    for &(i, k, j) in &slots {
        for &v in &base[i][k][j + 1..] {
            let u = base[i][k][j];
            let mut reduced = base.clone();
            remove(&mut reduced, u);
            remove(&mut reduced, v);
            for (u, v) in [(u, v), (v, u)] {
                for s in m.slots(&mut reduced, u) {
                    let mut p = reduced.clone();
                    s.put(&mut p, u);
                    for pos in s.j + 1..=p[s.i][s.k].len() {
                        p[s.i][s.k].insert(pos, v);
                        if m.route(s.i, &p[s.i]).is_some() {
                            let x = finish(m, q, p.clone(), best.internal.clone());
                            let score = value(m, q, &x);
                            if score > gain + EPS {
                                gain = score;
                                winner = Some(x);
                            }
                        }
                        p[s.i][s.k].remove(pos);
                    }
                }
            }
        }
    }
    let best = winner.unwrap_or(best);
    let mut score = value(m, q, &best);
    let mut next = None;
    for &v in best.declined.iter().chain(&best.external) {
        for (i, t) in best.plan.iter().enumerate() {
            for &u in t[1..].iter().flatten() {
                let mut reduced = best.plan.clone();
                remove(&mut reduced, u);
                for here in m.slots(&mut reduced, v).into_iter().filter(|s| s.i == i) {
                    let mut plan = reduced.clone();
                    here.put(&mut plan, v);
                    for s in m.slots(&mut plan, u) {
                        let mut p = plan.clone();
                        s.put(&mut p, u);
                        let mut inside = best.internal.clone();
                        inside.push(v);
                        let x = finish(m, q, p, inside);
                        let gain = value(m, q, &x);
                        if gain > score + EPS {
                            score = gain;
                            next = Some(x);
                        }
                    }
                }
            }
        }
    }
    next.unwrap_or(best)
}

fn rescue(m: &Model, q: &Market, mut best: Answer) -> Answer {
    // Idle paid time is still available to rescue genuinely profitable declines.
    for v in best.declined.clone() {
        if !best.declined.contains(&v) {
            continue;
        }
        let mut gain = EPS;
        let mut pick = None;
        for slot in m.slots(&mut best.plan, v) {
            let (d, end) = m.route(slot.i, &best.plan[slot.i]).unwrap();
            let o = q.offers[v];
            let net = (o.margin + o.penalty) as f64 + q.truck(d, end)
                - q.truck(d + slot.extra, slot.finish);
            if net > gain {
                gain = net;
                pick = Some(slot);
            }
        }
        if let Some(s) = pick {
            s.put(&mut best.plan, v);
            best.internal.push(v);
            best = finish(m, q, best.plan, best.internal);
        }
    }
    best
}

fn improve(m: &Model, q: &Market, mut best: Answer) -> Answer {
    for v in best.internal.clone() {
        let mut t = best.plan.clone();
        remove(&mut t, v);
        let left = best.internal.iter().copied().filter(|&u| u != v).collect();
        let trial = finish(m, q, t, left);
        if value(m, q, &trial) > value(m, q, &best) + EPS {
            best = trial;
        }
    }
    for &v in &m.state.new {
        if best.internal.contains(&v) {
            continue;
        }
        for u in best.internal.clone().into_iter().chain([0]) {
            let mut t = best.plan.clone();
            if u != 0 {
                remove(&mut t, u);
            }
            for slot in m.slots(&mut t, v) {
                let mut p = t.clone();
                slot.put(&mut p, v);
                let mut left: Trip = best.internal.iter().copied().filter(|&w| w != u).collect();
                left.push(v);
                let trial = finish(m, q, p, left);
                if value(m, q, &trial) > value(m, q, &best) + EPS {
                    best = trial;
                    break;
                }
            }
            if best.internal.contains(&v) {
                break;
            }
        }
    }
    for v in best.internal.clone() {
        let mut t = best.plan.clone();
        remove(&mut t, v);
        for slot in m.slots(&mut t, v) {
            let mut p = t.clone();
            slot.put(&mut p, v);
            let trial = finish(m, q, p, best.internal.clone());
            if value(m, q, &trial) > value(m, q, &best) + EPS {
                best = trial;
            }
        }
    }
    // Restore flexibility of all depot cargo while pricing broken links.
    let old: Trip = m
        .state
        .plan
        .iter()
        .flat_map(|t| t[1..].iter().flatten().copied())
        .collect();
    for v in old {
        let mut t = best.plan.clone();
        remove(&mut t, v);
        for slot in m.slots(&mut t, v) {
            let mut p = t.clone();
            slot.put(&mut p, v);
            let trial = finish(m, q, p, best.internal.clone());
            if value(m, q, &trial) > value(m, q, &best) + EPS {
                best = trial;
            }
        }
    }
    best
}
