use super::*;
// Guided ejection pool. The candidate is deliberately incomplete; all its
// individual routes stay feasible. Only an empty pool may be committed.
pub(super) fn squeeze(m: &Model, s: &mut Search, rng: &mut Rng, inc: &mut Plan, steps: usize) {
    if inc.len() < 2
        || m.p.stops.iter().map(|x| x.q).sum::<usize>() > (inc.len() - 1) * m.p.capacity
    {
        return;
    }
    let mut count = vec![1usize; m.d.len()];
    let deficit_for = |r: &Route, v: usize| {
        (r.iter().map(|&x| m.p.stops[x].q).sum::<usize>() + m.p.stops[v].q)
            .saturating_sub(m.p.capacity)
    };
    for attempt in 0..8 {
        if s.done() || inc.len() < 2 {
            return;
        }
        let mut plan = inc.clone();
        let mut order: Vec<_> = (0..plan.len()).collect();
        order.sort_by_key(|&i| plan[i].len());
        let mut left = plan.remove(order[attempt % order.len()]);
        if steps == 1200 && attempt % 2 == 1 {
            // Partition the backlog by scarcity using route-specific slack.
            let labels: Vec<_> = plan.iter().map(|r| m.labels(r)).collect();
            left.sort_by_cached_key(|&v| {
                let mut slots = 0;
                for (j, r) in plan.iter().enumerate() {
                    for k in 0..=r.len() {
                        slots += usize::from(m.insert(r, &labels[j], v, k).is_some());
                    }
                }
                std::cmp::Reverse(slots)
            });
        }
        let mut last = usize::MAX;
        let mut displaced = 0usize;
        for step in 0..steps {
            if step > 0 && step % 8 == 0 {
                // Change the assignment graph without abandoning a nearly complete repair.
                for _ in 0..12 {
                    let a = rng.pick(plan.len());
                    let b = rng.pick(plan.len());
                    if a == b || plan[a].len() < 2 {
                        continue;
                    }
                    let k = rng.pick(plan[a].len());
                    let v = plan[a][k];
                    let l = m.labels(&plan[b]);
                    if let Some(i) =
                        (0..=plan[b].len()).find(|&i| m.insert(&plan[b], &l, v, i).is_some())
                    {
                        plan[a].remove(k);
                        plan[b].insert(i, v);
                        break;
                    }
                }
            }
            if s.done() {
                return;
            }
            // At a large backlog, insert the stop with fewest remaining slots.
            if steps == 1200 && left.len() > 3 && step % 4 == 0 {
                let mut tight = (usize::MAX, 0);
                let labels: Vec<_> = plan.iter().map(|r| m.labels(r)).collect();
                for (idx, &v) in left.iter().enumerate() {
                    let mut slots = 0;
                    for (r, l) in plan.iter().zip(&labels) {
                        for k in 0..=r.len() {
                            if m.insert(r, l, v, k).is_some() {
                                slots += 1;
                            }
                        }
                        if slots >= tight.0 {
                            break;
                        }
                    }
                    if slots > 0 {
                        tight = tight.min((slots, idx));
                    }
                }
                if tight.0 != usize::MAX {
                    let end = left.len() - 1;
                    left.swap(tight.1, end);
                }
            }
            let v = left.pop().unwrap();
            let mut direct = vec![];
            for (j, r) in plan.iter().enumerate() {
                let l = m.labels(r);
                for k in 0..=r.len() {
                    if !s.tick() {
                        return;
                    }
                    if let Some((c, delay)) = m.insert(r, &l, v, k) {
                        direct.push((c + 0.2 * delay, j, k));
                    }
                }
            }
            if !direct.is_empty() {
                direct.sort_by(|a, b| a.0.total_cmp(&b.0));
                let (_, j, k) = direct[rng.pick(direct.len().min(3))];
                plan[j].insert(k, v);
                last = usize::MAX;
                if left.is_empty() {
                    *inc = plan;
                    return;
                }
                continue;
            }
            count[v] += 1;
            let mut best = usize::MAX;
            let mut opts = vec![];
            for (j, r) in plan.iter().enumerate() {
                if j == last && !(steps == 1200 && plan.len() <= 4) {
                    continue;
                }
                let deficit = deficit_for(r, v);
                for (h, &u) in r.iter().enumerate() {
                    if (j == last && u == displaced) || count[u] > best || m.p.stops[u].q < deficit
                    {
                        continue;
                    }
                    let mut rest = r.clone();
                    rest.remove(h);
                    let l = m.labels(&rest);
                    for k in 0..=rest.len() {
                        if !s.tick() {
                            return;
                        }
                        if m.insert(&rest, &l, v, k).is_some() {
                            if count[u] < best {
                                opts.clear();
                                best = count[u];
                            }
                            opts.push((j, h, k));
                        }
                    }
                }
            }
            // A pair may be easier to re-home than one repeatedly blocked stop.
            if best > 2 {
                let mut pairs = Vec::new();
                for (j, r) in plan.iter().enumerate() {
                    if j == last && !(steps == 1200 && plan.len() <= 4) {
                        continue;
                    }
                    let deficit = deficit_for(r, v);
                    for h in 0..r.len() {
                        for g in 0..h {
                            if m.p.stops[r[h]].q + m.p.stops[r[g]].q < deficit {
                                continue;
                            }
                            if j == last && (r[h] == displaced || r[g] == displaced) {
                                continue;
                            }
                            let price = count[r[h]] + count[r[g]];
                            if price > best {
                                continue;
                            }
                            let mut rest = r.clone();
                            rest.remove(h);
                            rest.remove(g);
                            let l = m.labels(&rest);
                            for k in 0..=rest.len() {
                                if !s.tick() {
                                    return;
                                }
                                if m.insert(&rest, &l, v, k).is_some() {
                                    if price < best {
                                        best = price;
                                        pairs.clear();
                                    }
                                    pairs.push((j, h, g, k));
                                }
                            }
                        }
                    }
                }
                if !pairs.is_empty() {
                    let (j, h, g, k) = pairs[rng.pick(pairs.len())];
                    displaced = v;
                    left.push(plan[j].remove(h));
                    left.push(plan[j].remove(g));
                    plan[j].insert(k, v);
                    last = j;
                    continue;
                }
            }
            if opts.is_empty() {
                break;
            }
            let (j, h, k) = opts[rng.pick(opts.len())];
            last = j;
            displaced = v;
            left.push(plan[j].remove(h));
            plan[j].insert(k, v);
        }
    }
}
