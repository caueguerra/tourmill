use super::*;

// The warp score rewinds the clock at a missed deadline, avoiding multiple
// charges for a single delay. Zero penalty is equivalent to full feasibility.
fn warp(m: &Model, r: &[usize]) -> f64 {
    let mut clock = m.p.stops[0].open;
    let mut last = 0;
    let mut q = 0;
    let mut late = 0.;
    for &v in r.iter().chain(&[0]) {
        let n = &m.p.stops[v];
        q += n.q;
        let t = (clock + m.d[last][v]).max(n.open);
        late += (t - n.close).max(0.);
        clock = t.min(n.close) + n.service;
        last = v;
    }
    late + q.saturating_sub(m.p.capacity) as f64
}
fn valid(m: &Model, r: &[usize]) -> bool {
    let mut clock = m.p.stops[0].open;
    let mut last = 0;
    let mut q = 0;
    for &v in r.iter().chain(&[0]) {
        let n = &m.p.stops[v];
        q += n.q;
        clock = (clock + m.d[last][v]).max(n.open);
        if clock > n.close + EPS || q > m.p.capacity {
            return false;
        }
        clock += n.service;
        last = v;
    }
    true
}
// Work in a private plan with one fewer truck. All customers stay assigned.
pub(super) fn search(m: &Model, s: &mut Search, rng: &mut Rng, p: &mut Plan) {
    if p.len() < 2 || m.p.stops.iter().map(|v| v.q).sum::<usize>() > (p.len() - 1) * m.p.capacity {
        return;
    }
    let mut order: Vec<_> = (0..p.len()).collect();
    order.sort_by_key(|&i| p[i].len());
    for &idx in order.iter().take(5) {
        let mut t = p.clone();
        let left = t.remove(idx);
        for v in left {
            let mut best = (f64::INFINITY, 0, 0);
            for (i, r) in t.iter_mut().enumerate() {
                let prev = warp(m, r);
                for k in 0..=r.len() {
                    if !s.tick() {
                        return;
                    }
                    r.insert(k, v);
                    let score = warp(m, r) - prev;
                    r.remove(k);
                    if score < best.0 {
                        best = (score, i, k);
                    }
                }
            }
            t[best.1].insert(best.2, v);
        }
        let mut loss: Vec<_> = t.iter().map(|r| warp(m, r)).collect();
        for step in 0..30000 {
            if !s.tick() {
                return;
            }
            let Some(i) = loss.iter().position(|&v| v > EPS) else {
                if t.iter().all(|r| valid(m, r)) {
                    t.retain(|r| !r.is_empty());
                    *p = t;
                    return;
                }
                break;
            };
            let j = rng.pick(t.len());
            if i == j {
                continue;
            }
            let mut a = t[i].clone();
            let mut b = t[j].clone();
            let k = rng.pick(a.len());
            let h = rng.pick(b.len() + 1);
            match rng.pick(3) {
                0 if !b.is_empty() => {
                    let y = rng.pick(b.len());
                    std::mem::swap(&mut a[k], &mut b[y]);
                }
                1 => {
                    let tail = a.split_off(k);
                    a.extend(b.split_off(h));
                    b.extend(tail);
                }
                _ => b.insert(h, a.remove(k)),
            }
            let x = warp(m, &a);
            let y = warp(m, &b);
            let delta = x + y - loss[i] - loss[j];
            let temp = 4. * (1. - step as f64 / 30000.) + 0.01;
            if delta <= 0. || (-delta / temp).exp() > rng.pick(1_000_000) as f64 / 1e6 {
                t[i] = a;
                t[j] = b;
                loss[i] = x;
                loss[j] = y;
            }
        }
    }
}
