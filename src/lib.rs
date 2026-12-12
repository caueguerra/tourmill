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
                Some(Instant::now() + t.saturating_sub(Duration::from_millis(35))),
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
    savings.sort_unstable();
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

pub fn solve(p: &Problem, _seed: u64, budget: Budget) -> (Routes, u64) {
    let mut s = Search::new(budget);
    let d = distances(p);
    let mut routes = construct(p, &d, &mut s);
    for r in &mut routes {
        two_opt(r, &d, &mut s);
    }
    (routes, s.moves)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn replay() {
        let p = Problem {
            capacity: 5,
            demand: vec![0, 1, 2, 3],
            xy: vec![(0, 0), (1, 1), (2, 0), (3, 2)],
        };
        for n in [0, 1, 2, 10] {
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
