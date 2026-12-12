//! Solomon VRPTW. Each route stores only customers; depot 0 is implicit.
mod squeeze;
mod window;
use std::time::{Duration, Instant};

const EPS: f64 = 1e-9;
type Route = Vec<usize>;
type Plan = Vec<Route>;

pub struct Stop {
    pub x: f64,
    pub y: f64,
    pub q: usize,
    pub open: f64,
    pub close: f64,
    pub service: f64,
}
pub struct Instance {
    pub fleet: usize,
    pub capacity: usize,
    pub stops: Vec<Stop>,
}
pub struct Report {
    pub routes: Plan,
    pub first: Duration,
    pub moves: u64,
}
struct Search {
    deadline: Instant,
    moves: u64,
}
impl Search {
    fn done(&self) -> bool {
        Instant::now() >= self.deadline
    }
    fn tick(&mut self) -> bool {
        self.moves += 1;
        !self.moves.is_multiple_of(256) || !self.done()
    }
}
struct Model<'a> {
    p: &'a Instance,
    d: Vec<Vec<f64>>,
}
struct Labels {
    load: usize,
    depart: Vec<f64>,
    latest: Vec<f64>,
}
impl<'a> Model<'a> {
    fn new(p: &'a Instance) -> Self {
        let d = p
            .stops
            .iter()
            .map(|a| {
                p.stops
                    .iter()
                    .map(|b| (a.x - b.x).hypot(a.y - b.y))
                    .collect()
            })
            .collect();
        Self { p, d }
    }
    // depart[i] follows prefix length i. latest[i] is the last service start
    // at suffix node i consistent with every later window, including depot.
    fn labels(&self, r: &[usize]) -> Labels {
        let mut depart = Vec::with_capacity(r.len() + 1);
        depart.push(self.p.stops[0].open);
        let mut load = 0;
        let mut prev = 0;
        for (i, &v) in r.iter().enumerate() {
            let node = &self.p.stops[v];
            load += node.q;
            depart.push((depart[i] + self.d[prev][v]).max(node.open) + node.service);
            prev = v;
        }
        let mut latest = vec![self.p.stops[0].close; r.len() + 1];
        let mut next = 0;
        for i in (0..r.len()).rev() {
            let v = r[i];
            let node = &self.p.stops[v];
            latest[i] = node
                .close
                .min(latest[i + 1] - node.service - self.d[v][next]);
            next = v;
        }
        Labels {
            load,
            depart,
            latest,
        }
    }
    fn insert(&self, r: &[usize], l: &Labels, v: usize, i: usize) -> Option<(f64, f64)> {
        let node = &self.p.stops[v];
        if l.load + node.q > self.p.capacity {
            return None;
        }
        let a = if i == 0 { 0 } else { r[i - 1] };
        let b = r.get(i).copied().unwrap_or(0);
        let start = (l.depart[i] + self.d[a][v]).max(node.open);
        let arrive = start + node.service + self.d[v][b];
        if start > node.close + EPS || arrive > l.latest[i] + EPS {
            return None;
        }
        let wait = self.p.stops[b].open;
        let shift = arrive.max(wait) - (l.depart[i] + self.d[a][b]).max(wait);
        Some((self.d[a][v] + self.d[v][b] - self.d[a][b], shift))
    }
}
pub fn probe(p: &Instance, r: &[usize]) -> Vec<(usize, usize, bool)> {
    let m = Model::new(p);
    let l = m.labels(r);
    let mut result = Vec::new();
    for v in 1..p.stops.len() {
        if !r.contains(&v) {
            for i in 0..=r.len() {
                result.push((v, i, m.insert(r, &l, v, i).is_some()));
            }
        }
    }
    result
}

// Deterministic sequential I1: score distance and push-forward at the next
// stop, then compare that best slot with a direct trip from the depot.
struct Rng(u64);
impl Rng {
    fn pick(&mut self, n: usize) -> usize {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 as usize) % n
    }
}
fn construct(m: &Model, s: &mut Search, policy: usize) -> Option<Plan> {
    let mut left: Vec<_> = (1..m.p.stops.len()).collect();
    let mut plan = vec![];
    while !left.is_empty() {
        if s.done() {
            return None;
        }
        if plan.len() == m.p.fleet {
            return rescue(m, s, plan, left);
        }
        let priority = |v: usize| match policy {
            0 => m.d[0][v],
            1 => -m.p.stops[v].close,
            _ => m.p.stops[v].open,
        };
        let k = (0..left.len())
            .max_by(|&i, &j| priority(left[i]).total_cmp(&priority(left[j])))
            .unwrap();
        let first = left.remove(k);
        m.insert(&[], &m.labels(&[]), first, 0)?;
        let mut r = vec![first];
        loop {
            let l = m.labels(&r);
            let mut best = (f64::INFINITY, 0, 0);
            for (k, &v) in left.iter().enumerate() {
                for i in 0..=r.len() {
                    if !s.tick() {
                        return None;
                    }
                    if let Some((travel, delay)) = m.insert(&r, &l, v, i) {
                        let score = if policy < 3 {
                            0.7 * travel + 0.3 * delay - 2.0 * m.d[0][v]
                        } else {
                            let alpha = (policy % 11) as f64 / 10.;
                            let lambda = ((policy / 11) % 6) as f64 * 0.4;
                            alpha * travel + (1. - alpha) * delay - lambda * m.d[0][v]
                        };
                        if score < best.0 {
                            best = (score, k, i);
                        }
                    }
                }
            }
            if !best.0.is_finite() {
                break;
            }
            r.insert(best.2, left.remove(best.1));
        }
        plan.push(r);
    }
    Some(plan)
}
fn rescue(m: &Model, s: &mut Search, mut plan: Plan, mut left: Route) -> Option<Plan> {
    left.sort_by(|&a, &b| m.p.stops[b].close.total_cmp(&m.p.stops[a].close));
    while let Some(v) = left.pop() {
        let mut best = (f64::INFINITY, 0, 0);
        for (k, r) in plan.iter().enumerate() {
            let l = m.labels(r);
            for i in 0..=r.len() {
                if !s.tick() {
                    return None;
                }
                if let Some((c, _)) = m.insert(r, &l, v, i) {
                    if c < best.0 {
                        best = (c, k, i);
                    }
                }
            }
        }
        if !best.0.is_finite() {
            return None;
        }
        plan[best.1].insert(best.2, v);
    }
    Some(plan)
}
// Regret is measured across trucks, not neighboring positions on one truck.
fn repair(m: &Model, s: &mut Search, plan: &mut Plan, mut left: Route) -> bool {
    let mut labels: Vec<_> = plan.iter().map(|r| m.labels(r)).collect();
    while !left.is_empty() {
        let mut pick = (f64::INFINITY, 0, 0, 0);
        for (k, &v) in left.iter().enumerate() {
            let mut best = (f64::INFINITY, 0, 0);
            let mut second = f64::INFINITY;
            for (j, r) in plan.iter().enumerate() {
                let mut slot = (f64::INFINITY, 0);
                for i in 0..=r.len() {
                    if !s.tick() {
                        return false;
                    }
                    if let Some((c, _)) = m.insert(r, &labels[j], v, i) {
                        if c < slot.0 {
                            slot = (c, i);
                        }
                    }
                }
                if slot.0 < best.0 {
                    second = best.0;
                    best = (slot.0, j, slot.1);
                } else {
                    second = second.min(slot.0);
                }
            }
            if !best.0.is_finite() {
                return false;
            }
            let priority = best.0 - second.min(1e6);
            if priority < pick.0 {
                pick = (priority, k, best.1, best.2);
            }
        }
        let (_, k, j, i) = pick;
        plan[j].insert(i, left.swap_remove(k));
        labels[j] = m.labels(&plan[j]);
    }
    true
}
fn eject(
    m: &Model,
    s: &mut Search,
    plan: &mut Plan,
    v: usize,
    blocked: usize,
    depth: usize,
) -> bool {
    let mut direct = (f64::INFINITY, 0, 0);
    for (j, r) in plan.iter().enumerate() {
        if j == blocked {
            continue;
        }
        let l = m.labels(r);
        for i in 0..=r.len() {
            if !s.tick() {
                return false;
            }
            if let Some((c, _)) = m.insert(r, &l, v, i) {
                if c < direct.0 {
                    direct = (c, j, i);
                }
            }
        }
    }
    if direct.0.is_finite() {
        plan[direct.1].insert(direct.2, v);
        return true;
    }
    if depth == 0 {
        return false;
    }
    let mut options = vec![];
    for (j, r) in plan.iter().enumerate() {
        if j == blocked {
            continue;
        }
        for k in 0..r.len() {
            let mut rest = r.clone();
            let u = rest.remove(k);
            let l = m.labels(&rest);
            for i in 0..=rest.len() {
                if !s.tick() {
                    return false;
                }
                if let Some((c, _)) = m.insert(&rest, &l, v, i) {
                    let freedom = m.p.stops[u].close - m.p.stops[u].open;
                    let detour = length(m, &rest) - length(m, r);
                    options.push((c + detour - 0.1 * freedom, j, k, i));
                }
            }
        }
    }
    options.sort_by(|a, b| a.0.total_cmp(&b.0));
    for (_, j, k, i) in options.into_iter().take(6) {
        let u = plan[j].remove(k);
        plan[j].insert(i, v);
        if eject(m, s, plan, u, j, depth - 1) {
            return true;
        }
        plan[j].remove(i);
        plan[j].insert(k, u);
    }
    false
}
fn reduce(m: &Model, s: &mut Search, plan: &mut Plan) {
    'again: while plan.len() > 1 && !s.done() {
        let mut order: Vec<_> = (0..plan.len()).collect();
        order.sort_by_key(|&i| plan[i].len());
        for i in order {
            let mut trial = plan.clone();
            let left = trial.remove(i);
            if repair(m, s, &mut trial, left.clone()) {
                *plan = trial;
                continue 'again;
            }
            let mut trial = plan.clone();
            trial.remove(i);
            if left
                .iter()
                .all(|&v| eject(m, s, &mut trial, v, usize::MAX, 3))
            {
                *plan = trial;
                continue 'again;
            }
        }
        break;
    }
}
fn relocate(m: &Model, s: &mut Search, plan: &mut Plan) {
    loop {
        if s.done() {
            return;
        }
        let labels: Vec<_> = plan.iter().map(|r| m.labels(r)).collect();
        let mut best = (-EPS, 0, 0, 0, 0);
        for (i, r) in plan.iter().enumerate() {
            for (k, &v) in r.iter().enumerate() {
                let mut shorter = r.clone();
                shorter.remove(k);
                let base = length(m, &shorter) - length(m, r);
                if base >= best.0 {
                    continue;
                }
                let after = m.labels(&shorter);
                for (j, dest) in plan.iter().enumerate() {
                    let (to, l) = if i == j {
                        (&shorter, &after)
                    } else {
                        (dest, &labels[j])
                    };
                    if l.load + m.p.stops[v].q > m.p.capacity {
                        continue;
                    }
                    for pos in 0..=to.len() {
                        if !s.tick() {
                            return;
                        }
                        if let Some((c, _)) = m.insert(to, l, v, pos) {
                            if base + c < best.0 {
                                best = (base + c, i, k, j, pos);
                            }
                        }
                    }
                }
            }
        }
        let (delta, i, k, j, pos) = best;
        if delta >= -EPS {
            return;
        }
        let v = plan[i].remove(k);
        plan[j].insert(pos, v);
        plan.retain(|r| !r.is_empty());
    }
}
// Concatenate a feasible prefix and suffix at the chosen cuts.
fn joins(
    m: &Model,
    a: &[usize],
    i: usize,
    b: &[usize],
    j: usize,
    la: &Labels,
    lb: &Labels,
) -> bool {
    let x = if i == 0 { 0 } else { a[i - 1] };
    let y = b.get(j).copied().unwrap_or(0);
    la.depart[i] + m.d[x][y] <= lb.latest[j] + EPS
}
fn tails(m: &Model, s: &mut Search, p: &mut Plan) {
    'restart: while !s.done() {
        let labels: Vec<_> = p.iter().map(|r| m.labels(r)).collect();
        for i in 0..p.len() {
            for j in 0..i {
                let (a, b) = (&p[i], &p[j]);
                let (la, lb) = (&labels[i], &labels[j]);
                let mut qa = 0;
                for k in 0..=a.len() {
                    if k > 0 {
                        qa += m.p.stops[a[k - 1]].q;
                    }
                    let mut qb = 0;
                    for l in 0..=b.len() {
                        if !s.tick() {
                            return;
                        }
                        if l > 0 {
                            qb += m.p.stops[b[l - 1]].q;
                        }
                        if qa + lb.load - qb > m.p.capacity || qb + la.load - qa > m.p.capacity {
                            continue;
                        }
                        let (x, y) = (
                            if k > 0 { a[k - 1] } else { 0 },
                            a.get(k).copied().unwrap_or(0),
                        );
                        let (u, v) = (
                            if l > 0 { b[l - 1] } else { 0 },
                            b.get(l).copied().unwrap_or(0),
                        );
                        if m.d[x][v] + m.d[u][y] + EPS >= m.d[x][y] + m.d[u][v] {
                            continue;
                        }
                        if joins(m, a, k, b, l, la, lb) && joins(m, b, l, a, k, lb, la) {
                            let t = p[i].split_off(k);
                            let w = p[j].split_off(l);
                            p[i].extend(w);
                            p[j].extend(t);
                            p.retain(|r| !r.is_empty());
                            continue 'restart;
                        }
                    }
                }
            }
        }
        break;
    }
}
fn swap_star(m: &Model, s: &mut Search, p: &mut Plan) {
    'improve: while !s.done() {
        for i in 0..p.len() {
            for j in 0..i {
                let (a, b) = (&p[i], &p[j]);
                let old = length(m, a) + length(m, b);
                for (k, &u) in a.iter().enumerate() {
                    let mut x = a.clone();
                    x.remove(k);
                    let lx = m.labels(&x);
                    for (h, &v) in b.iter().enumerate() {
                        if !s.tick() {
                            return;
                        }
                        let best_slot = |r: &Route, l: &Labels, w| {
                            (0..=r.len())
                                .filter_map(|z| m.insert(r, l, w, z).map(|(c, _)| (c, z)))
                                .min_by(|a, b| a.0.total_cmp(&b.0))
                        };
                        let Some((c, z)) = best_slot(&x, &lx, v) else {
                            continue;
                        };
                        let mut y = b.clone();
                        y.remove(h);
                        if let Some((e, t)) = best_slot(&y, &m.labels(&y), u) {
                            if length(m, &x) + length(m, &y) + c + e + EPS < old {
                                x.insert(z, v);
                                y.insert(t, u);
                                p[i] = x;
                                p[j] = y;
                                continue 'improve;
                            }
                        }
                    }
                }
            }
        }
        break;
    }
}
fn length(m: &Model, r: &[usize]) -> f64 {
    let mut last = 0;
    let mut cost = 0.0;
    for &v in r {
        cost += m.d[last][v];
        last = v;
    }
    cost + m.d[last][0]
}
fn distance(m: &Model, p: &Plan) -> f64 {
    p.iter().map(|r| length(m, r)).sum()
}
fn better(m: &Model, a: &Plan, b: &Plan) -> bool {
    a.len() < b.len() || (a.len() == b.len() && distance(m, a) + EPS < distance(m, b))
}
fn ruin(m: &Model, s: &mut Search, rng: &mut Rng, plan: &mut Plan) -> bool {
    let v = 1 + rng.pick(m.d.len() - 1);
    let mut left: Route = (1..m.d.len()).collect();
    left.sort_by(|&a, &b| m.d[v][a].total_cmp(&m.d[v][b]));
    left.truncate(4 + rng.pick(14));
    let mut removed = vec![false; m.d.len()];
    for &u in &left {
        removed[u] = true;
    }
    for r in plan.iter_mut() {
        r.retain(|&u| !removed[u]);
    }
    if !repair(m, s, plan, left) {
        return false;
    }
    plan.retain(|r| !r.is_empty());
    true
}
pub fn solve(p: &Instance, seed: u64, budget: Duration) -> Option<Report> {
    let start = Instant::now();
    let mut s = Search {
        deadline: start + budget.saturating_sub(Duration::from_millis(30)),
        moves: 0,
    };
    let m = Model::new(p);
    let mut routes = (0..3).find_map(|policy| construct(&m, &mut s, policy))?;
    let first = start.elapsed();
    reduce(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    reduce(&m, &mut s, &mut routes);
    for policy in 1..=2 {
        if let Some(mut trial) = construct(&m, &mut s, policy) {
            reduce(&m, &mut s, &mut trial);
            relocate(&m, &mut s, &mut trial);
            reduce(&m, &mut s, &mut trial);
            if better(&m, &trial, &routes) {
                routes = trial;
            }
        }
    }
    relocate(&m, &mut s, &mut routes);
    reduce(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    tails(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    swap_star(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    let mut rng = Rng(seed.max(1));
    // Preserve the best; build a challenger by transplanting temporally
    // compatible routes from independently educated parents.
    let mut parents = Vec::new();
    for _ in 0..16 {
        if s.done() {
            break;
        }
        if let Some(mut t) = construct(&m, &mut s, 3 + rng.pick(66)) {
            reduce(&m, &mut s, &mut t);
            relocate(&m, &mut s, &mut t);
            tails(&m, &mut s, &mut t);
            reduce(&m, &mut s, &mut t);
            swap_star(&m, &mut s, &mut t);
            relocate(&m, &mut s, &mut t);
            parents.push(t.clone());
            if better(&m, &t, &routes) {
                routes = t;
            }
        }
    }
    for _ in 0..128 {
        if s.done() {
            break;
        }
        let mut t = routes.clone();
        if !ruin(&m, &mut s, &mut rng, &mut t) {
            continue;
        }
        tails(&m, &mut s, &mut t);
        relocate(&m, &mut s, &mut t);
        if better(&m, &t, &routes) {
            routes = t;
        }
    }
    squeeze::squeeze(&m, &mut s, &mut rng, &mut routes, 300);
    tails(&m, &mut s, &mut routes);
    swap_star(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    // Repair the detours from successful eliminations on the new fleet.
    for _ in 0..128 {
        if s.done() {
            break;
        }
        let mut t = routes.clone();
        if !ruin(&m, &mut s, &mut rng, &mut t) {
            continue;
        }
        relocate(&m, &mut s, &mut t);
        tails(&m, &mut s, &mut t);
        if better(&m, &t, &routes) {
            routes = t;
        }
    }
    // Escape a frozen assignment by moving one feasible stop at a time,
    // including uphill moves. Only a fully consolidated branch can return.
    for _ in 0..3 {
        if s.done() {
            break;
        }
        let mut t = routes.clone();
        for _ in 0..40 {
            let i = rng.pick(t.len());
            let j = rng.pick(t.len());
            if i == j || t[i].len() == 1 {
                continue;
            }
            let k = rng.pick(t[i].len());
            let v = t[i][k];
            let l = m.labels(&t[j]);
            if let Some(pos) = (0..=t[j].len()).find(|&h| m.insert(&t[j], &l, v, h).is_some()) {
                t[i].remove(k);
                t[j].insert(pos, v);
            }
        }
        squeeze::squeeze(&m, &mut s, &mut rng, &mut t, 150);
        tails(&m, &mut s, &mut t);
        relocate(&m, &mut s, &mut t);
        if better(&m, &t, &routes) {
            routes = t;
        }
    }
    // Independent distance cleanup after the last guided squeeze.
    relocate(&m, &mut s, &mut routes);
    tails(&m, &mut s, &mut routes);
    swap_star(&m, &mut s, &mut routes);
    // Time-space neighborhoods measured by unavoidable waiting or lateness.
    let mut current = routes.clone();
    let mut history = [distance(&m, &routes); 24];
    for step in 0..500 {
        if s.done() {
            break;
        }
        let mut trial = current.clone();
        let anchor = 1 + rng.pick(m.d.len() - 1);
        let mut left: Route = (1..m.d.len()).collect();
        let related = |v: usize| {
            let (a, b) = (&p.stops[anchor], &p.stops[v]);
            let gap = (a.open - b.close).max(b.open - a.close).max(0.);
            m.d[v][anchor] + 0.15 * gap
        };
        left.sort_by(|&a, &b| related(a).total_cmp(&related(b)));
        left.truncate(3 + rng.pick(20));
        let mut gone = vec![false; m.d.len()];
        for &v in &left {
            gone[v] = true;
        }
        for r in &mut trial {
            r.retain(|&v| !gone[v]);
        }
        if !repair(&m, &mut s, &mut trial, left) {
            continue;
        }
        trial.retain(|r| !r.is_empty());
        tails(&m, &mut s, &mut trial);
        relocate(&m, &mut s, &mut trial);
        if better(&m, &trial, &routes) {
            routes.clone_from(&trial);
        }
        if trial.len() < current.len() {
            history.fill(distance(&m, &trial));
        }
        if distance(&m, &trial) <= history[step % 24] || better(&m, &trial, &current) {
            current = trial;
        }
        history[step % 24] = distance(&m, &current);
    }
    s.deadline = start + budget.saturating_sub(Duration::from_millis(100));
    squeeze::squeeze(&m, &mut s, &mut rng, &mut routes, 2500);
    s.deadline = start + budget.saturating_sub(Duration::from_millis(30));
    tails(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    swap_star(&m, &mut s, &mut routes);
    for donor in &parents {
        if s.done() {
            break;
        }
        for r in donor {
            if routes.contains(r) {
                continue;
            }
            let mut trial = routes.clone();
            for part in &mut trial {
                part.retain(|v| !r.contains(v));
            }
            trial.retain(|part| !part.is_empty());
            trial.push(r.clone());
            if trial.len() > routes.len() {
                let k = (0..trial.len() - 1)
                    .min_by_key(|&i| trial[i].len())
                    .unwrap();
                let left = trial.remove(k);
                if !repair(&m, &mut s, &mut trial, left) {
                    continue;
                }
            }
            tails(&m, &mut s, &mut trial);
            relocate(&m, &mut s, &mut trial);
            if better(&m, &trial, &routes) {
                routes = trial;
            }
        }
    }
    // Use the remaining time for independent ejection attempts, preserving a
    // small window for post-elimination reordering. Stop at the load bound.
    let bound = p
        .stops
        .iter()
        .map(|x| x.q)
        .sum::<usize>()
        .div_ceil(p.capacity);
    s.deadline = start + budget.saturating_sub(Duration::from_millis(65));
    while !s.done() && routes.len() > bound {
        let n = routes.len();
        routes.rotate_left(1);
        squeeze::squeeze(&m, &mut s, &mut rng, &mut routes, 1200);
        if routes.len() < n {
            break;
        }
    }
    s.deadline = start + budget.saturating_sub(Duration::from_millis(30));
    tails(&m, &mut s, &mut routes);
    relocate(&m, &mut s, &mut routes);
    swap_star(&m, &mut s, &mut routes);
    window::polish(&m, &mut s, &mut routes);
    for _ in 0..256 {
        if s.done() {
            break;
        }
        let mut candidate = routes.clone();
        if !ruin(&m, &mut s, &mut rng, &mut candidate) {
            continue;
        }
        tails(&m, &mut s, &mut candidate);
        relocate(&m, &mut s, &mut candidate);
        if better(&m, &candidate, &routes) {
            routes = candidate;
        }
    }
    // Explore small order changes after closing assignment search. Exact
    // service labels permit the best feasible position, not only reversal.
    let mut polish_round = 0usize;
    while !s.done() {
        polish_round += 1;
        let mut t = routes.clone();
        let center = 1 + rng.pick(m.d.len() - 1);
        let mut left: Route = (1..m.d.len()).collect();
        if polish_round.is_multiple_of(3) {
            let mut clock = vec![0.; m.d.len()];
            for r in &t {
                let labels = m.labels(r);
                for (i, &v) in r.iter().enumerate() {
                    clock[v] = labels.depart[i + 1];
                }
            }
            left.sort_by(|&a, &b| {
                (clock[a] - clock[center])
                    .abs()
                    .total_cmp(&(clock[b] - clock[center]).abs())
            });
        } else {
            left.sort_by(|&a, &b| m.d[center][a].total_cmp(&m.d[center][b]));
        }
        left.truncate(2 + rng.pick(8));
        for r in &mut t {
            r.retain(|v| !left.contains(v));
        }
        if polish_round.is_multiple_of(5) {
            // Price scarce destination slots by incremental delay, not just travel.
            let mut complete = true;
            while !left.is_empty() {
                let u = left.swap_remove(rng.pick(left.len()));
                let mut choice = (f64::INFINITY, 0, 0);
                for (i, r) in t.iter().enumerate() {
                    let l = m.labels(r);
                    for k in 0..=r.len() {
                        if !s.tick() {
                            complete = false;
                            break;
                        }
                        if let Some((c, h)) = m.insert(r, &l, u, k) {
                            let score = c + 0.15 * h;
                            if score < choice.0 {
                                choice = (score, i, k);
                            }
                        }
                    }
                }
                if !complete || !choice.0.is_finite() {
                    complete = false;
                    break;
                }
                t[choice.1].insert(choice.2, u);
            }
            if complete {
                t.retain(|r| !r.is_empty());
                tails(&m, &mut s, &mut t);
                if better(&m, &t, &routes) {
                    routes = t;
                }
            }
            continue;
        }
        // Reuse labels until a route changes; one complete set per micro-repair.
        let mut labels: Vec<_> = t.iter().map(|r| m.labels(r)).collect();
        let mut complete = true;
        while !left.is_empty() {
            let v = left.swap_remove(rng.pick(left.len()));
            let mut best = (f64::INFINITY, 0, 0);
            for (j, r) in t.iter().enumerate() {
                if labels[j].load + p.stops[v].q > p.capacity {
                    continue;
                }
                for i in 0..=r.len() {
                    if !s.tick() {
                        complete = false;
                        break;
                    }
                    if let Some((c, _)) = m.insert(r, &labels[j], v, i) {
                        if c < best.0 {
                            best = (c, j, i);
                        }
                    }
                }
            }
            if !complete || !best.0.is_finite() {
                complete = false;
                break;
            }
            t[best.1].insert(best.2, v);
            labels[best.1] = m.labels(&t[best.1]);
        }
        if complete {
            t.retain(|r| !r.is_empty());
            relocate(&m, &mut s, &mut t);
            if better(&m, &t, &routes) {
                routes = t;
            }
        }
    }
    Some(Report {
        routes,
        first,
        moves: s.moves,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn random_cut_labels_match_forward_replay() {
        let mut state = 337u64;
        let mut rand = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            ((state >> 32) % 20) as f64
        };
        for _ in 0..60 {
            let mut stops = vec![Stop {
                x: 0.,
                y: 0.,
                q: 0,
                open: 1.,
                close: 400.,
                service: 0.,
            }];
            for i in 0..12 {
                let open = 40. * (i % 6) as f64 + rand();
                stops.push(Stop {
                    x: rand(),
                    y: rand(),
                    q: 1,
                    open,
                    close: open + 55.,
                    service: rand() / 4.,
                });
            }
            let p = Instance {
                fleet: 4,
                capacity: 20,
                stops,
            };
            let m = Model::new(&p);
            let a: Route = (1..=6).collect();
            let b: Route = (7..=12).collect();
            for i in 0..=6 {
                for j in 0..=6 {
                    let mut now = 1.;
                    let mut prev = 0;
                    let mut valid = true;
                    for &v in a[..i].iter().chain(&b[j..]).chain(&[0]) {
                        let node = &p.stops[v];
                        now = (now + m.d[prev][v]).max(node.open);
                        valid &= now <= node.close + EPS;
                        now += node.service;
                        prev = v;
                    }
                    assert_eq!(joins(&m, &a, i, &b, j, &m.labels(&a), &m.labels(&b)), valid);
                }
            }
        }
    }
}
