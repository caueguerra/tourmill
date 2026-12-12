//! Single-threaded CVRP solver. Routes contain customer IDs; depot 0 is implicit.
pub mod dynamic;
pub mod vrptw;
mod pool;
mod window;
use std::time::{Duration, Instant};

pub struct Problem {
    pub capacity: i32,
    pub demand: Vec<i32>,
    pub xy: Vec<(i32, i32)>,
}

pub enum Budget {
    Wall(Duration),
    Moves(u64),
}

type Routes = Vec<Vec<usize>>;
type Dist = Vec<Vec<i32>>;

struct Search {
    until: Option<Instant>,
    limit: u64,
    moves: u64,
}
impl Search {
    fn new(budget: Budget) -> Self {
        let (until, limit) = match budget {
            Budget::Wall(t) => (
                Some(
                    Instant::now()
                        + t.saturating_sub((t * 35 / 1000).max(Duration::from_millis(4))),
                ),
                u64::MAX,
            ),
            Budget::Moves(n) => (None, n),
        };
        Self {
            until,
            limit,
            moves: 0,
        }
    }
    fn done(&self) -> bool {
        self.moves >= self.limit || self.until.is_some_and(|t| Instant::now() >= t)
    }
    fn tick(&mut self) -> bool {
        if self.moves >= self.limit || (self.moves.is_multiple_of(1024) && self.done()) {
            return false;
        }
        self.moves += 1;
        true
    }
}

fn distances(p: &Problem) -> Dist {
    p.xy.iter()
        .map(|&(x, y)| {
            p.xy.iter()
                .map(|&(u, v)| {
                    let dx = f64::from(x - u);
                    let dy = f64::from(y - v);
                    (dx * dx + dy * dy).sqrt().round() as i32
                })
                .collect()
        })
        .collect()
}

fn construct(p: &Problem, d: &Dist, s: &mut Search) -> Routes {
    let n = d.len();
    let mut routes: Routes = (0..n).map(|i| vec![i]).collect();
    routes[0].clear();
    let mut owner: Vec<_> = (0..n).collect();
    let mut load = p.demand.clone();
    let mut savings = Vec::new();
    for i in 1..n {
        for j in i + 1..n {
            savings.push((d[i][j] - d[0][i] - d[0][j], i, j));
        }
    }
    // Construction savings are bounded integers on the X coordinate scale.
    // Stable counting sort preserves lexicographic ties from generation order.
    let span = d[0].iter().max().copied().unwrap_or(0) as usize * 2;
    if span <= n * 64 {
        let mut buckets = vec![Vec::new(); span + 1];
        for (delta, i, j) in savings.drain(..) {
            if delta <= 0 {
                buckets[(-delta) as usize].push((delta, i, j));
            }
        }
        savings.extend(buckets.into_iter().rev().flatten());
    } else {
        savings.sort_unstable();
    }
    for (delta, i, j) in savings {
        if delta > 0 || !s.tick() {
            break;
        }
        let (a, b) = (owner[i], owner[j]);
        if a == b || load[a] + load[b] > p.capacity {
            continue;
        }
        if routes[a][0] != i && routes[a].last() != Some(&i) {
            continue;
        }
        if routes[b][0] != j && routes[b].last() != Some(&j) {
            continue;
        }
        if routes[a][0] == i {
            routes[a].reverse();
        }
        if routes[b][0] != j {
            routes[b].reverse();
        }
        let tail = std::mem::take(&mut routes[b]);
        for &v in &tail {
            owner[v] = a;
        }
        routes[a].extend(tail);
        load[a] += load[b];
    }
    routes.retain(|r| !r.is_empty());
    routes
}

fn edge(r: &[usize], k: usize) -> (usize, usize) {
    (
        if k == 0 { 0 } else { r[k - 1] },
        r.get(k).copied().unwrap_or(0),
    )
}

fn two_opt(r: &mut [usize], d: &Dist, s: &mut Search) {
    'again: loop {
        for i in 0..r.len() {
            let (a, b) = edge(r, i);
            for j in i + 2..=r.len() {
                if !s.tick() {
                    return;
                }
                let (c, e) = edge(r, j);
                if d[a][c] + d[b][e] < d[a][b] + d[c][e] {
                    r[i..j].reverse();
                    continue 'again;
                }
            }
        }
        break;
    }
}

fn load(r: &[usize], p: &Problem) -> i32 {
    r.iter().map(|&v| p.demand[v]).sum()
}
fn insert_cost(r: &[usize], i: usize, v: usize, d: &Dist) -> i32 {
    let (a, b) = edge(r, i);
    d[a][v] + d[v][b] - d[a][b]
}
fn remove_cost(r: &[usize], i: usize, d: &Dist) -> i32 {
    let (a, v) = edge(r, i);
    let b = edge(r, i + 1).1;
    d[a][b] - d[a][v] - d[v][b]
}
fn replace(r: &[usize], i: usize, v: usize, d: &Dist) -> i32 {
    let (l, u) = edge(r, i);
    let h = edge(r, i + 1).1;
    d[l][v] + d[v][h] - d[l][u] - d[u][h]
}
fn reinsert(r: &[usize], i: usize, v: usize, d: &Dist) -> (i32, usize) {
    let mut best = (replace(r, i, v, d), i);
    let base = remove_cost(r, i, d);
    for k in 0..=r.len() {
        if k != i && k != i + 1 {
            best = best.min((base + insert_cost(r, k, v, d), k - usize::from(k > i)));
        }
    }
    best
}
fn cheapest(r: &[usize], v: usize, d: &Dist) -> (i32, usize) {
    (0..=r.len())
        .map(|k| (insert_cost(r, k, v, d), k))
        .min()
        .unwrap()
}
// A removal destroys just two edges. When the cheapest edge survives,
// it competes only with the new edge created across the gap.
fn cached(r: &[usize], i: usize, v: usize, d: &Dist, (cost, k): (i32, usize)) -> i32 {
    if k == i || k == i + 1 {
        reinsert(r, i, v, d).0
    } else {
        replace(r, i, v, d).min(remove_cost(r, i, d) + cost)
    }
}
fn cross(a: &[usize], i: usize, b: &[usize], j: usize, d: &Dist) -> i32 {
    let (u, v) = edge(a, i);
    let (x, y) = edge(b, j);
    d[u][y] + d[x][v] - d[u][v] - d[x][y]
}
fn improve(
    a: &mut Vec<usize>,
    b: &mut Vec<usize>,
    p: &Problem,
    d: &Dist,
    s: &mut Search,
    both: bool,
) -> bool {
    let spare = p.capacity - load(b, p);
    let mut best = (0, 0, 0);
    for (i, &v) in a.iter().enumerate() {
        if p.demand[v] > spare {
            continue;
        }
        let base = remove_cost(a, i, d);
        for j in 0..=b.len() {
            if !s.tick() {
                return false;
            }
            best = best.min((base + insert_cost(b, j, v, d), i, j));
        }
    }
    if !both {
        if best.0 >= 0 {
            return false;
        }
        b.insert(best.2, a.remove(best.1));
        return true;
    }
    let room = p.capacity - load(a, p);
    let mut swap = (0, 0, 0);
    let mut incoming = vec![None; b.len()];
    let mut evict = [0i32; 64];
    if b.len() <= evict.len() {
        for (j, slot) in evict.iter_mut().take(b.len()).enumerate() {
            *slot = remove_cost(b, j, d);
        }
    }
    for (i, &u) in a.iter().enumerate() {
        let removal = remove_cost(a, i, d);
        let mut outgoing = None;
        for (j, &v) in b.iter().enumerate() {
            if !s.tick() {
                return false;
            }
            let diff = p.demand[u] - p.demand[v];
            if diff <= spare && -diff <= room {
                let x = *incoming[j].get_or_insert_with(|| cheapest(a, v, d));
                if b.len() <= evict.len() {
                    // Any missed improvement must involve a new gap edge.
                    let bound = replace(a, i, v, d).min(removal + x.0) + evict[j] - 1;
                    if bound >= swap.0.min(best.0) {
                        continue;
                    }
                }
                let y = *outgoing.get_or_insert_with(|| cheapest(b, u, d));
                swap = swap.min((cached(a, i, v, d, x) + cached(b, j, u, d, y), i, j));
            }
        }
    }
    let mut tail = (0, 0, 0);
    let mut qa = p.capacity - room;
    let mut lower = 0;
    let mut top = p.capacity - spare;
    for i in 0..=a.len() {
        while top - qa > room && lower < b.len() {
            top -= p.demand[b[lower]];
            lower += 1;
        }
        let mut qb = top;
        for j in lower..=b.len() {
            if qa - qb > spare {
                break;
            }
            if qb - qa <= room {
                if !s.tick() {
                    return false;
                }
                tail = tail.min((cross(a, i, b, j, d), i, j));
            }
            if let Some(&v) = b.get(j) {
                qb -= p.demand[v];
            }
        }
        if let Some(&u) = a.get(i) {
            qa -= p.demand[u];
        }
    }
    if tail.0 < best.0.min(swap.0) {
        let x = a.split_off(tail.1);
        a.extend(b.split_off(tail.2));
        b.extend(x);
        return true;
    }
    if swap.0 < best.0 {
        let (u, v) = (a[swap.1], b[swap.2]);
        let ia = reinsert(a, swap.1, v, d).1;
        let ib = reinsert(b, swap.2, u, d).1;
        a.remove(swap.1);
        b.remove(swap.2);
        a.insert(ia, v);
        b.insert(ib, u);
        return true;
    }
    if best.0 >= 0 {
        return false;
    }
    b.insert(best.2, a.remove(best.1));
    true
}
fn descent(
    routes: &mut Routes,
    p: &Problem,
    d: &Dist,
    s: &mut Search,
    prior: &[Vec<usize>],
    nearby: &[Vec<bool>],
) {
    let mut active = Vec::with_capacity(routes.len());
    for r in routes.iter_mut() {
        let changed = !prior.contains(r);
        if changed {
            two_opt(r, d, s);
        }
        active.push(changed);
    }
    let n = routes.len();
    let words = n.div_ceil(64);
    let mut dirty = vec![0u64; n * words];
    let mark = |dirty: &mut [u64], i: usize| {
        dirty[i * words..(i + 1) * words].fill(!0);
        for row in dirty.chunks_exact_mut(words) {
            row[i / 64] |= 1 << (i % 64);
        }
    };
    for (i, &changed) in active.iter().enumerate() {
        if changed {
            mark(&mut dirty, i);
        }
    }
    let mut changed = true;
    while changed && !s.done() {
        changed = false;
        for i in 0..routes.len() {
            let mut cursor = 0;
            while cursor < n {
                let idx = i * words + cursor / 64;
                let bits = dirty[idx] & (!0u64 << (cursor % 64));
                if bits == 0 {
                    cursor = (cursor / 64 + 1) * 64;
                    continue;
                }
                let j = cursor / 64 * 64 + bits.trailing_zeros() as usize;
                if j >= n {
                    break;
                }
                cursor = j + 1;
                dirty[idx] &= !(1 << (j % 64));
                if i == j {
                    continue;
                }
                let (left, right) = routes.split_at_mut(i.max(j));
                let (a, b) = if i < j {
                    (&mut left[i], &mut right[0])
                } else {
                    (&mut right[0], &mut left[j])
                };
                if !prior.is_empty() && !a.iter().any(|&u| b.iter().any(|&v| nearby[u][v])) {
                    continue;
                }
                if improve(
                    a,
                    b,
                    p,
                    d,
                    s,
                    dirty[j * words + i / 64] & (1 << (i % 64)) != 0,
                ) {
                    mark(&mut dirty, i);
                    mark(&mut dirty, j);
                    two_opt(a, d, s);
                    two_opt(b, d, s);
                    changed = true;
                }
            }
        }
    }
    routes.retain(|r| !r.is_empty());
}
struct Rng(u64);
impl Rng {
    fn pick(&mut self, n: usize) -> usize {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        (self.0 as usize) % n
    }
}
fn total(routes: &Routes, d: &Dist) -> i32 {
    routes
        .iter()
        .map(|r| {
            (0..=r.len())
                .map(|k| {
                    let (a, b) = edge(r, k);
                    d[a][b]
                })
                .sum::<i32>()
        })
        .sum()
}
fn perturb(
    routes: &mut Routes,
    p: &Problem,
    d: &Dist,
    s: &mut Search,
    rng: &mut Rng,
    neighbors: &[Vec<usize>],
) -> bool {
    let center = 1 + rng.pick(d.len() - 1);
    let mut ids = Vec::new();
    if rng.pick(3) == 0 {
        let chosen = routes.iter().find(|r| r.contains(&center)).unwrap();
        ids.clone_from(chosen);
    } else {
        let list = &neighbors[center];
        ids.extend_from_slice(&list[..(5 + rng.pick(24)).min(list.len())]);
    }
    let mut gone = vec![false; d.len()];
    for &v in &ids {
        gone[v] = true;
    }
    for r in routes.iter_mut() {
        r.retain(|&v| !gone[v]);
    }
    routes.retain(|r| !r.is_empty());
    let mut loads: Vec<_> = routes.iter().map(|r| load(r, p)).collect();
    let heavy = rng.pick(4) == 0;
    if heavy {
        ids.sort_unstable_by_key(|&v| p.demand[v]);
    }
    while !ids.is_empty() {
        let k = if heavy {
            ids.len() - 1
        } else {
            rng.pick(ids.len())
        };
        let v = ids.swap_remove(k);
        let mut best = (2 * d[0][v], routes.len(), 0);
        for (i, r) in routes.iter().enumerate() {
            if loads[i] + p.demand[v] > p.capacity {
                continue;
            }
            for j in 0..=r.len() {
                if !s.tick() {
                    return false;
                }
                best = best.min((insert_cost(r, j, v, d), i, j));
            }
        }
        let (_, i, j) = best;
        if i == routes.len() {
            routes.push(vec![]);
            loads.push(0);
        }
        routes[i].insert(j, v);
        loads[i] += p.demand[v];
    }
    true
}
// A customer is ejected from each of three routes and inserted at the next vacancy.
fn cycles(routes: &mut Routes, p: &Problem, d: &Dist, s: &mut Search, near: &[Vec<bool>]) {
    let n = d.len();
    let mut pos = vec![(0, 0); n];
    let mut adj = vec![vec![]; n];
    let mut costs = vec![i32::MAX; n * n];
    for (i, r) in routes.iter().enumerate() {
        for (k, &v) in r.iter().enumerate() {
            pos[v] = (i, k);
        }
    }
    for (i, r) in routes.iter().enumerate() {
        let room = p.capacity - load(r, p);
        for (k, &v) in r.iter().enumerate() {
            for u in 1..n {
                if pos[u].0 == i || !near[u][v] || p.demand[u] - p.demand[v] > room {
                    continue;
                }
                if !s.tick() {
                    return;
                }
                adj[u].push(v);
                costs[u * n + v] = replace(r, k, u, d);
            }
        }
    }
    let mut best = (0, 0, 0, 0);
    for u in 1..n {
        for &v in &adj[u] {
            for &w in &adj[v] {
                if !s.tick() {
                    return;
                }
                if costs[w * n + u] != i32::MAX {
                    best = best.min((
                        costs[w * n + u] + costs[u * n + v] + costs[v * n + w],
                        u,
                        v,
                        w,
                    ));
                }
            }
        }
    }
    let (delta, u, v, w) = best;
    if delta < 0 {
        for (x, y) in [(u, v), (v, w), (w, u)] {
            let (i, k) = pos[y];
            routes[i][k] = x;
        }
    }
}
pub fn solve(p: &Problem, seed: u64, budget: Budget) -> (Routes, u64) {
    let report = observed(p, seed, budget);
    (report.routes, report.moves)
}

pub struct Report {
    pub initial: Routes,
    pub first: Duration,
    pub best: Duration,
    pub cost: i32,
    pub routes: Routes,
    pub moves: u64,
}

pub fn observed(p: &Problem, seed: u64, budget: Budget) -> Report {
    let start = Instant::now();
    let fast = matches!(budget, Budget::Wall(t) if t <= Duration::from_millis(250));
    let mut s = Search::new(budget);
    let d = distances(p);
    let mut routes = construct(p, &d, &mut s);
    let first_time = start.elapsed();
    let mut neighbors = vec![Vec::new(); d.len()];
    let mut nearby = vec![vec![false; d.len()]; d.len()];
    for (i, row) in d.iter().enumerate().skip(1) {
        let mut list: Vec<_> = (1..d.len()).collect();
        if fast && list.len() > 28 {
            list.select_nth_unstable_by_key(28, |&v| (row[v], v));
            list.truncate(28);
            list.sort_unstable_by_key(|&v| (row[v], v));
        } else {
            list.sort_unstable_by_key(|&v| row[v]);
        }
        for &v in list.iter().take(20) {
            nearby[i][v] = true;
            nearby[v][i] = true;
        }
        list.truncate(28);
        neighbors[i] = list;
    }
    let initial = routes.clone();
    let mut record = total(&routes, &d);
    let mut best_time = first_time;
    let mut observe = |cost| {
        if cost < record {
            record = cost;
            best_time = start.elapsed();
        }
    };
    descent(&mut routes, p, &d, &mut s, &[], &nearby);
    let mut rng = Rng(seed.max(1));
    let mut pool = pool::Pool::default();
    let mut best = total(&routes, &d);
    observe(best);
    let finish = s.until;
    s.until = finish.map(|t| t - Duration::from_millis(3));
    let limit = s.limit;
    if d.len() > 4 {
        s.limit -= limit / 300;
    }
    let mut penalty = (best / (routes.len().max(1) as i32 * p.capacity)).max(1);
    // Race two independent stochastic trajectories. Preserve an incumbent
    // across the restart and let the second search inherit only the route pool.
    let start_routes = routes.clone();
    let mut first = None;
    let halfway = s
        .until
        .map(|t| Instant::now() + t.saturating_duration_since(Instant::now()) / 2);
    let promote_at = s
        .until
        .map(|t| Instant::now() + t.saturating_duration_since(Instant::now()) * 3 / 4);
    let mut stale = 0usize;
    let mut promoted = false;
    let mut excursion: Option<(Routes, i32, usize)> = None;
    let mut rounds = 0;
    while !s.done() && d.len() >= 3 {
        rounds += 1;
        if first.is_none()
            && (!fast || rounds >= 64)
            && (!fast || !promoted)
            && (halfway.is_some_and(|t| Instant::now() >= t) || s.moves >= s.limit / 2)
        {
            first = Some(if fast {
                routes.clone()
            } else {
                std::mem::replace(&mut routes, start_routes.clone())
            });
            best = total(&routes, &d);
            excursion = None;
            rng = Rng(seed.wrapping_mul(0x9e3779b97f4a7c15).max(1));
        }
        if !promoted
            && (promote_at.is_some_and(|t| Instant::now() >= t) || s.moves >= s.limit - s.limit / 4)
        {
            promoted = true;
            if let Some(ref other) = first {
                // Independently inherit each closed group of intersecting routes.
                let mut selected = vec![false; d.len()];
                let mut combined = Vec::new();
                for r in other {
                    if selected[r[0]] {
                        continue;
                    }
                    let mut group = vec![false; d.len()];
                    group[r[0]] = true;
                    loop {
                        let mut changed = false;
                        for part in other.iter().chain(&routes) {
                            if part.iter().any(|&v| group[v]) {
                                for &v in part {
                                    changed |= !group[v];
                                    group[v] = true;
                                }
                            }
                        }
                        if !changed {
                            break;
                        }
                    }
                    let parts = |set: &Routes| {
                        set.iter()
                            .filter(|r| group[r[0]])
                            .cloned()
                            .collect::<Routes>()
                    };
                    let (a, b) = (parts(other), parts(&routes));
                    combined.extend(if total(&a, &d) < total(&b, &d) { a } else { b });
                    for (x, y) in selected.iter_mut().zip(group) {
                        *x |= y;
                    }
                }
                if total(&combined, &d) < best.min(total(other, &d)) {
                    routes = combined;
                    best = total(&routes, &d);
                    excursion = None;
                }
                if total(other, &d) < best {
                    routes.clone_from(other);
                    best = total(&routes, &d);
                    excursion = None;
                }
            }
        }
        observe(best);
        let previous = s.moves;
        let source = excursion.as_ref().map_or(&routes, |x| &x.0);
        let mut trial = source.clone();
        let soften = rng.pick(4) == 0;
        if stale > 0 && stale.is_multiple_of(64) && promoted {
            // Rebuild a wedge of routes facing the same direction from the depot.
            let v = 1 + rng.pick(d.len() - 1);
            let (x, y) = p.xy[0];
            let angle = |i: usize| f64::from(p.xy[i].1 - y).atan2(f64::from(p.xy[i].0 - x));
            let phase = angle(v);
            let mut wedge = Vec::new();
            for r in &mut trial {
                r.retain(|&u| {
                    if (angle(u) - phase).cos() > 0.995 {
                        wedge.push(u);
                        false
                    } else {
                        true
                    }
                });
            }
            trial.retain(|r| !r.is_empty());
            wedge.sort_unstable_by_key(|&u| std::cmp::Reverse(d[0][u]));
            for u in wedge {
                let mut slot = (2 * d[0][u], trial.len(), 0);
                for (i, r) in trial.iter().enumerate() {
                    if load(r, p) + p.demand[u] <= p.capacity {
                        let (c, j) = cheapest(r, u, &d);
                        slot = slot.min((c, i, j));
                    }
                }
                if slot.1 == trial.len() {
                    trial.push(vec![]);
                }
                trial[slot.1].insert(slot.2, u);
            }
        } else if soften {
            // Allow overloaded insertions, then route excess to the least-cost
            // feasible slot before any incumbent comparison.
            let mut pending = Vec::new();
            let center = 1 + rng.pick(d.len() - 1);
            for &v in neighbors[center].iter().take(12) {
                let r = trial.iter_mut().find(|r| r.contains(&v)).unwrap();
                r.remove(r.iter().position(|&u| u == v).unwrap());
                pending.push(v);
            }
            let mut loads: Vec<_> = trial.iter().map(|r| load(r, p)).collect();
            while !pending.is_empty() {
                let v = pending.swap_remove(rng.pick(pending.len()));
                let (_, i, j) = trial
                    .iter()
                    .enumerate()
                    .map(|(i, r)| {
                        let (c, j) = cheapest(r, v, &d);
                        let extra = (loads[i] + p.demand[v] - p.capacity).max(0);
                        (c + penalty * extra, i, j)
                    })
                    .min()
                    .unwrap();
                trial[i].insert(j, v);
                loads[i] += p.demand[v];
            }
            let excess = loads.iter().any(|&q| q > p.capacity);
            penalty = if excess {
                (penalty + 1).min(1000)
            } else {
                (penalty - 1).max(1)
            };
            for (i, r) in trial.iter_mut().enumerate() {
                while loads[i] > p.capacity {
                    let j = (0..r.len())
                        .min_by_key(|&j| remove_cost(r, j, &d) - penalty * p.demand[r[j]])
                        .unwrap();
                    let v = r.remove(j);
                    loads[i] -= p.demand[v];
                    pending.push(v);
                }
            }
            for v in pending {
                let mut slot = (2 * d[0][v], trial.len(), 0);
                for (i, r) in trial.iter().enumerate() {
                    if loads[i] + p.demand[v] <= p.capacity {
                        let (c, j) = cheapest(r, v, &d);
                        slot = slot.min((c, i, j));
                    }
                }
                let (_, i, j) = slot;
                if i == trial.len() {
                    trial.push(vec![]);
                    loads.push(0);
                }
                trial[i].insert(j, v);
                loads[i] += p.demand[v];
            }
            trial.retain(|r| !r.is_empty());
        } else if !perturb(&mut trial, p, &d, &mut s, &mut rng, &neighbors) {
            break;
        }
        descent(&mut trial, p, &d, &mut s, source, &nearby);
        let value = total(&trial, &d);
        stale = if value < best { 0 } else { stale + 1 };
        if value < best + best / 50 {
            pool.record(&trial, &d);
        }
        if value <= best {
            routes = trial;
            excursion = None;
        } else if let Some((other, cost, ttl)) = &mut excursion {
            if value < *cost {
                *other = trial;
                *cost = value;
            }
            *ttl -= 1;
            if *ttl == 0 {
                excursion = None;
            }
        } else if soften && value - best < best / routes.len() as i32 / 10 {
            excursion = Some((trial, value, 5));
        }
        pool.record(&routes, &d);
        pool.recombine(&mut routes, &d, &mut s);
        best = total(&routes, &d);
        observe(best);
        if previous == s.moves && !s.tick() {
            break;
        }
    }
    if let Some(other) = first {
        if total(&other, &d) < best {
            routes = other;
        }
    }
    s.until = finish;
    s.limit = limit;
    cycles(&mut routes, p, &d, &mut s, &nearby);
    if fast {
        for r in &mut routes {
            if s.done() {
                break;
            }
            window::polish(r, &d, &mut s);
        }
    }
    let cost = total(&routes, &d);
    observe(cost);
    Report {
        initial,
        first: first_time,
        best: best_time,
        cost,
        routes,
        moves: s.moves,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn cost(r: &[usize], d: &Dist) -> i32 {
        (0..=r.len())
            .map(|k| {
                let (a, b) = edge(r, k);
                d[a][b]
            })
            .sum()
    }
    #[test]
    fn deltas() {
        let p = Problem {
            capacity: 10,
            demand: vec![0, 1, 2, 3, 2, 1],
            xy: vec![(0, 0), (4, 1), (7, 3), (0, 7), (3, 2), (1, 8)],
        };
        let d = distances(&p);
        let a = vec![1, 2, 3];
        let b = vec![4, 5];
        for i in 0..a.len() {
            for j in 0..=b.len() {
                let (mut l, mut h) = (a.clone(), b.clone());
                let t = l.split_off(i);
                l.extend(h.split_off(j));
                h.extend(t);
                assert_eq!(
                    cost(&l, &d) + cost(&h, &d) - cost(&a, &d) - cost(&b, &d),
                    cross(&a, i, &b, j, &d)
                );
                if j < b.len() {
                    let (diff, pos) = reinsert(&a, i, b[j], &d);
                    assert_eq!(diff, cached(&a, i, b[j], &d, cheapest(&a, b[j], &d)));
                    let mut q = a.clone();
                    q.remove(i);
                    q.insert(pos, b[j]);
                    assert_eq!(cost(&q, &d) - cost(&a, &d), diff);
                    let mut z = a.clone();
                    z[i] = b[j];
                    assert_eq!(cost(&z, &d) - cost(&a, &d), replace(&a, i, b[j], &d));
                }
                let (mut x, mut y) = (a.clone(), b.clone());
                y.insert(j, x.remove(i));
                assert_eq!(
                    cost(&x, &d) + cost(&y, &d) - cost(&a, &d) - cost(&b, &d),
                    remove_cost(&a, i, &d) + insert_cost(&b, j, a[i], &d)
                );
            }
        }
    }
    #[test]
    fn singleton_replay() {
        let p = Problem {
            capacity: 1,
            demand: vec![0, 1, 1],
            xy: vec![(0, 0), (4, 1), (7, 3)],
        };
        assert_eq!(solve(&p, 7, Budget::Moves(512)).1, 512);
    }
    #[test]
    fn replay() {
        let p = Problem {
            capacity: 5,
            demand: vec![0, 1, 2, 3],
            xy: vec![(0, 0), (1, 1), (2, 0), (3, 2)],
        };
        for n in [0, 1, 2, 10, 10000] {
            let run = || solve(&p, 42, Budget::Moves(n));
            let (r, m) = run();
            assert_eq!(run(), (r.clone(), m));
            assert!(m <= n);
            let mut v: Vec<_> = r.concat();
            v.sort_unstable();
            assert_eq!(v, [1, 2, 3]);
        }
    }
}
