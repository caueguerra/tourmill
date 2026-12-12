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
    for attempt in 0..8 {
        if s.done() || inc.len() < 2 {
            return;
        }
        let mut plan = inc.clone();
        let mut order: Vec<_> = (0..plan.len()).collect();
        order.sort_by_key(|&i| plan[i].len());
        let mut left = plan.remove(order[attempt % order.len()]);
        let mut last = usize::MAX;
        for _ in 0..steps {
            if s.done() {
                return;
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
                if j == last {
                    continue;
                }
                for (h, &u) in r.iter().enumerate() {
                    if count[u] > best {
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
                    if j == last {
                        continue;
                    }
                    for h in 0..r.len() {
                        for g in 0..h {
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
            left.push(plan[j].remove(h));
            plan[j].insert(k, v);
        }
    }
}
