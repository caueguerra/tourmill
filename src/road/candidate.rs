use super::*;

// Prefer a dispatch that releases drivers earlier, while still charging the
// length of the selected directed path and preserving old links.
fn price(m: &Model, p: &Plan) -> f64 {
    let mut sum = 0.;
    let mut delay = 0.;
    for (i, t) in p.iter().enumerate() {
        let (distance, end) = m.route(i, t).unwrap();
        delay += (end - m.state.now).powi(2);
        sum += distance + (end - m.state.now);
    }
    sum + 0.012 * delay + 2. * changes(m, p) as f64
}

// Cache departure time and distance of every unchanged driver. Reuse these
// exact envelopes until the corresponding manifest changes.
fn placement(
    m: &Model,
    t: &mut Plan,
    v: usize,
    base: &[(f64, f64)],
    weight: f64,
) -> Vec<(Slot, f64)> {
    let mut options = vec![];
    for (i, trips) in t.iter_mut().enumerate() {
        let r = &m.state.jobs[v];
        let truck = &m.state.trucks[i];
        let earliest = truck.available
            + if truck.node == 0 {
                0.
            } else {
                m.d[truck.node][0] + m.state.reload
            };
        if earliest + m.d[0][v] > r.due + EPS {
            continue;
        }
        for k in 1..=trips.len() {
            let new = k == trips.len();
            if new {
                trips.push(vec![]);
            }
            for j in 0..=trips[k].len() {
                trips[k].insert(j, v);
                if let Some((d, end)) = m.route(i, trips) {
                    let extra = d - base[i].0;
                    options.push((
                        Slot {
                            extra,
                            finish: end,
                            i,
                            k,
                            j,
                        },
                        extra + weight * (end - base[i].1),
                    ));
                }
                trips[k].remove(j);
            }
            if new {
                trips.pop();
            }
        }
    }
    options.sort_by(|a, b| {
        a.1.total_cmp(&b.1)
            .then(a.0.extra.total_cmp(&b.0.extra))
            .then(a.0.finish.total_cmp(&b.0.finish))
    });
    options
}
pub(super) fn choose(m: &Model, seed: u64) -> (Plan, Trip) {
    let (mut plan, mut jobs) = policy(m, seed);
    // Generate joint alternatives by selecting complete manifests from two
    // independent schedules. Only compatible components may be exchanged.
    let parent = plan.clone();
    let (alt, a) = policy(m, seed.wrapping_mul(0x9e3779b97f4a7c15));
    if a.len() > jobs.len() || (a.len() == jobs.len() && price(m, &alt) + EPS < price(m, &plan)) {
        plan = alt.clone();
        jobs = a;
    }
    let mut required = vec![false; m.d.len()];
    for &v in m.state.plan.iter().flatten().flatten() {
        required[v] = true;
    }
    let differing: Vec<_> = (0..parent.len()).filter(|&i| parent[i] != alt[i]).collect();
    if differing.len() <= 10 && !differing.is_empty() {
        for subset in 1..(1usize << differing.len()) - 1 {
            let mut use_alt = vec![false; parent.len()];
            for (k, &i) in differing.iter().enumerate() {
                use_alt[i] = subset >> k & 1 != 0;
            }
            if m.done() {
                break;
            }
            let mut seen = vec![false; m.d.len()];
            let mut fresh = vec![];
            let mut valid = true;
            for i in 0..parent.len() {
                let t = if !use_alt[i] { &parent[i] } else { &alt[i] };
                for &v in t.iter().flatten() {
                    if seen[v] {
                        valid = false;
                        break;
                    }
                    seen[v] = true;
                    if !required[v] {
                        fresh.push(v);
                    }
                }
                if !valid {
                    break;
                }
            }
            if !valid
                || fresh.len() < jobs.len()
                || required.iter().zip(seen).any(|(&a, b)| a && !b)
            {
                continue;
            }
            let t: Plan = (0..parent.len())
                .map(|i| {
                    if !use_alt[i] {
                        parent[i].clone()
                    } else {
                        alt[i].clone()
                    }
                })
                .collect();
            if fresh.len() > jobs.len() || price(m, &t) + EPS < price(m, &plan) {
                plan = t;
                jobs = fresh;
            }
        }
    }
    // Reinsert depot jobs on a randomized priority order. Price the full
    // directed time increment rather than distance alone.
    let mut random = seed.max(1);
    for _ in 0..96 {
        if m.done() {
            break;
        }
        let mut trial = m.state.plan.clone();
        let mut accepted = vec![];
        let mut order = m.state.new.clone();
        for k in 1..order.len() {
            random ^= random << 13;
            random ^= random >> 7;
            random ^= random << 17;
            order.swap(k, random as usize % (k + 1));
        }
        let mut base: Vec<_> = trial
            .iter()
            .enumerate()
            .map(|(i, t)| m.route(i, t).unwrap())
            .collect();
        for v in order {
            if let Some(&(slot, _)) = placement(m, &mut trial, v, &base, 2.).first() {
                slot.put(&mut trial, v);
                accepted.push(v);
                base[slot.i] = m.route(slot.i, &trial[slot.i]).unwrap();
            }
        }
        if accepted.len() > jobs.len()
            || (accepted.len() == jobs.len() && price(m, &trial) + EPS < price(m, &plan))
        {
            plan = trial;
            jobs = accepted;
        }
    }
    // For rushes with many alternatives, build manifests by marginal
    // opportunity cost instead of committing to an offer order.
    for round in 0..12 {
        let mut t = m.state.plan.clone();
        let mut left = m.state.new.clone();
        let mut a = vec![];
        let mut base: Vec<_> = t
            .iter()
            .enumerate()
            .map(|(i, trips)| m.route(i, trips).unwrap())
            .collect();
        while !left.is_empty() && !m.done() {
            let mut best = None;
            for (k, &v) in left.iter().enumerate() {
                let choices = placement(m, &mut t, v, &base, (round % 4) as f64);
                if let Some(&(slot, c)) = choices.first() {
                    let penalty = choices
                        .iter()
                        .find(|(x, _)| x.i != slot.i)
                        .map_or(100., |p| p.1)
                        - c;
                    let rank = c - (round / 4) as f64 * penalty;
                    if best.is_none_or(|(p, _, _)| rank < p) {
                        best = Some((rank, k, slot));
                    }
                }
            }
            let Some((_, k, slot)) = best else {
                break;
            };
            let v = left.remove(k);
            slot.put(&mut t, v);
            a.push(v);
            base[slot.i] = m.route(slot.i, &t[slot.i]).unwrap();
        }
        if a.len() > jobs.len() || (a.len() == jobs.len() && price(m, &t) + EPS < price(m, &plan)) {
            plan = t;
            jobs = a;
        }
    }
    // Improve the next depot return by moving unladen stops into another
    // truck's waiting slack. Protect all accepted promises.
    for _ in 0..4 {
        let mut best = price(m, &plan);
        let mut next = None;
        for i in 0..plan.len() {
            for k in 1..plan[i].len() {
                for j in 0..plan[i][k].len() {
                    if m.done() {
                        break;
                    }
                    let mut tmp = plan.clone();
                    let v = tmp[i][k].remove(j);
                    if tmp[i][k].is_empty() {
                        tmp[i].remove(k);
                    }
                    for slot in m.slots(&mut tmp, v) {
                        let mut t = tmp.clone();
                        slot.put(&mut t, v);
                        let p = price(m, &t);
                        if p + EPS < best {
                            best = p;
                            next = Some(t);
                        }
                    }
                }
            }
        }
        if let Some(t) = next {
            plan = t;
        } else {
            break;
        }
    }
    // Only reorder loaded goods on the same driver. Include the actual
    // endpoint of a locked leg, never the interpolated vehicle location.
    let mut best_price = price(m, &plan);
    for i in 0..plan.len() {
        let mut best = None;
        for j in 0..plan[i][0].len() {
            for k in 0..plan[i][0].len() {
                if k == j {
                    continue;
                }
                let mut trial = plan.clone();
                let v = trial[i][0].remove(j);
                trial[i][0].insert(k, v);
                if m.route(i, &trial[i]).is_none() {
                    continue;
                }
                let p = price(m, &trial);
                if p + EPS < best_price {
                    best = Some(trial);
                    best_price = p;
                }
            }
        }
        if let Some(t) = best {
            plan = t;
        }
    }
    // Compare both directed approaches to each blocked stop. Repair by
    // resequencing its nearest depot neighbors before admitting it.
    for &v in &m.state.new {
        if jobs.contains(&v) || m.done() {
            continue;
        }
        let mut near: Trip = plan
            .iter()
            .flat_map(|t| t[1..].iter().flatten().copied())
            .collect();
        let saving =
            |w: usize| (m.d[w][0] + m.d[0][v] - m.d[w][v]).max(m.d[v][0] + m.d[0][w] - m.d[v][w]);
        near.sort_by(|&a, &b| saving(b).total_cmp(&saving(a)));
        near.truncate(5);
        let mut tmp = plan.clone();
        for t in &mut tmp {
            for k in (1..t.len()).rev() {
                t[k].retain(|x| !near.contains(x));
                if t[k].is_empty() {
                    t.remove(k);
                }
            }
        }
        let mut best = None;
        near.push(v);
        for _ in 0..48 {
            for k in 1..near.len() {
                random ^= random << 13;
                random ^= random >> 7;
                random ^= random << 17;
                near.swap(k, random as usize % (k + 1));
            }
            let mut trial = tmp.clone();
            if admit(m, &mut trial, &near).len() != near.len() {
                continue;
            }
            let p = price(m, &trial);
            if best.as_ref().is_none_or(|(c, _)| p < *c) {
                best = Some((p, trial));
            }
        }
        if let Some((_, t)) = best {
            plan = t;
            jobs.push(v);
        }
    }
    // Consolidate nearby offers when an expensive return forces a future
    // crossing: remove a singleton and rebuild its next driver pair.
    for i in 0..plan.len() {
        if m.done() || plan[i].len() < 2 || plan[i][1].len() != 1 {
            continue;
        }
        let v = plan[i][1][0];
        let mut tmp = plan.clone();
        tmp[i].remove(1);
        let mut best = price(m, &plan);
        for slot in m.slots(&mut tmp, v) {
            if slot.i == i {
                continue;
            }
            let mut t = tmp.clone();
            slot.put(&mut t, v);
            let val = price(m, &t) - m.state.reload;
            if val < best - EPS && t[slot.i].len() == tmp[slot.i].len() {
                best = val;
                plan = t;
            }
        }
    }
    // Break routes into overlapping windows at expensive directed arcs.
    // Honor actual locks and capacity with a complete replay for each order.
    for i in 0..plan.len() {
        for k in 1..plan[i].len() {
            for j in 0..plan[i][k].len().saturating_sub(2) {
                let mut prev = price(m, &plan);
                let mut winner = None;
                for order in [[1, 0, 2], [2, 0, 1], [0, 2, 1], [1, 2, 0], [2, 1, 0]] {
                    let mut t = plan.clone();
                    for (pos, u) in order.into_iter().enumerate() {
                        t[i][k][j + pos] = plan[i][k][j + u];
                    }
                    if m.route(i, &t[i]).is_some() {
                        let p = price(m, &t);
                        if p + EPS < prev {
                            winner = Some(t);
                            prev = p;
                        }
                    }
                }
                if let Some(t) = winner {
                    plan = t;
                }
            }
        }
    }
    // Improve the admitted subset at unchanged cardinality.
    for &v in &m.state.new {
        if jobs.contains(&v) {
            continue;
        }
        for &u in &jobs.clone() {
            let mut tmp = plan.clone();
            for t in &mut tmp {
                for k in (1..t.len()).rev() {
                    t[k].retain(|&x| x != u);
                    if t[k].is_empty() {
                        t.remove(k);
                    }
                }
            }
            if let Some(slot) = m.slots(&mut tmp, v).first() {
                slot.put(&mut tmp, v);
                if price(m, &tmp) + EPS < price(m, &plan) {
                    plan = tmp;
                    let idx = jobs.iter().position(|&w| w == u).unwrap();
                    jobs[idx] = v;
                    break;
                }
            }
        }
    }
    // Hold ready trucks for a future full load when today's optional trip
    // is just one remote stop. Never release a previously promised order.
    if m.state.close - m.state.now > 90. {
        for trips in &mut plan {
            for k in (1..trips.len()).rev() {
                let v = trips[k][0];
                if trips[k].len() == 1 && jobs.contains(&v) && m.d[0][v] + m.d[v][0] > 24. {
                    trips.remove(k);
                    jobs.retain(|&x| x != v);
                }
            }
        }
    }
    (plan, jobs)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fixture() -> Snapshot {
        let jobs = (0..4)
            .map(|i| Request {
                x: i as f64,
                y: 0.,
                release: 0.,
                open: 0.,
                due: 60.,
                service: 1.,
                demand: 1,
            })
            .collect();
        Snapshot {
            now: 2.,
            close: 60.,
            reload: 4.,
            capacity: 3,
            jobs,
            trucks: vec![Truck {
                node: 1,
                available: 5.,
                load: 1,
                lock: 1,
                until: 5.,
                onboard: vec![1],
            }],
            new: vec![3],
            canceled: vec![],
            plan: vec![vec![vec![1], vec![2]]],
            minutes: vec![
                vec![0., 3., 6., 9.],
                vec![9., 0., 3., 6.],
                vec![6., 9., 0., 3.],
                vec![3., 6., 9., 0.],
            ],
            distance: vec![
                vec![0., 2., 9., 10.],
                vec![10., 0., 7., 8.],
                vec![3., 5., 0., 1.],
                vec![2., 4., 11., 0.],
            ],
        }
    }
    #[test]
    fn randomized_screen_preserves_all_legal_slots() {
        let mut x = 723u64;
        let mut draw = || {
            x ^= x << 13;
            x ^= x >> 7;
            x ^= x << 17;
            (x % 16 + 1) as f64
        };
        for _ in 0..256 {
            let mut s = fixture();
            for (i, row) in s.minutes.iter_mut().enumerate() {
                for (j, v) in row.iter_mut().enumerate() {
                    if i != j {
                        *v = draw();
                    }
                }
            }
            for k in 0..4 {
                for i in 0..4 {
                    for j in 0..4 {
                        s.minutes[i][j] = s.minutes[i][j].min(s.minutes[i][k] + s.minutes[k][j]);
                    }
                }
            }
            s.jobs[3].open = draw();
            s.jobs[3].due = s.jobs[3].open + draw() + 10.;
            s.jobs[3].demand = draw() as usize % 3 + 1;
            let m = Model::new(&s, Instant::now() + Duration::from_secs(1));
            let mut plan = s.plan.clone();
            let base = m.route(0, &plan[0]).unwrap();
            let exact = m.slots(&mut plan, 3);
            let slots = placement(&m, &mut plan, 3, &[base], 2.);
            assert_eq!(exact.len(), slots.len());
            assert!(exact.iter().all(|s| slots.iter().any(|(a, _)| (
                s.i, s.k, s.j, s.finish, s.extra
            ) == (
                a.i, a.k, a.j, a.finish, a.extra
            ))));
            assert_eq!(plan, s.plan);
        }
    }
    #[test]
    fn asymmetric_return_and_insertion() {
        let mut state = fixture();
        for limit in [28., 32., 33., 60.] {
            state.close = limit;
            let m = Model::new(&state, Instant::now() + Duration::from_secs(1));
            // Serve at 5, depot at 15, reload until 19, then 6+1+6 minutes.
            let Some(base) = m.route(0, &state.plan[0]) else {
                assert!(limit < 32.);
                continue;
            };
            assert_eq!(base, (22., 32.));
            let mut plan = state.plan.clone();
            let slots = placement(&m, &mut plan, 3, &[base], 1.);
            let exact = m.slots(&mut plan, 3);
            assert_eq!(exact.len(), slots.len());
            for (slot, _) in slots {
                let mut trial = plan.clone();
                slot.put(&mut trial, 3);
                let (cost, time) = m.route(0, &trial[0]).unwrap();
                assert_eq!(cost - base.0, slot.extra);
                assert_eq!(time, slot.finish);
                if trial[0][1] == [2, 3] {
                    assert_eq!((cost, time), (22., 33.));
                }
                if trial[0][1] == [3, 2] {
                    assert_eq!((cost, time), (34., 45.));
                }
            }
        }
    }
}
