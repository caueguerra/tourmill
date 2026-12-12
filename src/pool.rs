use super::*;
use std::collections::BTreeMap;

#[derive(Default)]
pub(super) struct Pool {
    cols: BTreeMap<Vec<usize>, (i32, Vec<usize>)>,
    rounds: usize,
}
struct Cover<'a> {
    columns: Vec<(u128, i32, &'a Vec<usize>)>,
    by_stop: Vec<Vec<usize>>,
    dual: Vec<i32>,
    best: i32,
    choice: Vec<usize>,
    nodes: usize,
}
impl Cover<'_> {
    fn branch(&mut self, open: u128, cost: i32, stack: &mut Vec<usize>, s: &mut Search) {
        if self.nodes == 0 || cost >= self.best || s.done() {
            return;
        }
        self.nodes -= 1;
        if open == 0 {
            self.best = cost;
            self.choice.clone_from(stack);
            return;
        }
        let mut bits = open;
        let mut lower = cost;
        let mut pivot = (usize::MAX, 0);
        while bits != 0 {
            let k = bits.trailing_zeros() as usize;
            bits &= bits - 1;
            lower += self.dual[k];
            pivot = pivot.min((self.by_stop[k].len(), k));
        }
        if lower >= self.best {
            return;
        }
        for i in 0..self.by_stop[pivot.1].len() {
            if self.nodes == 0 || !s.tick() {
                break;
            }
            let idx = self.by_stop[pivot.1][i];
            let (mask, value, _) = self.columns[idx];
            if open & mask == mask {
                stack.push(idx);
                self.branch(open ^ mask, cost + value, stack, s);
                stack.pop();
            }
        }
    }
}
impl Pool {
    pub(super) fn record(&mut self, routes: &Routes, d: &Dist) {
        for r in routes {
            let mut key = r.clone();
            key.sort_unstable();
            let cost = (0..=r.len())
                .map(|i| {
                    let (u, v) = edge(r, i);
                    d[u][v]
                })
                .sum();
            if self.cols.get(&key).is_none_or(|x| x.0 > cost) {
                self.cols.insert(key, (cost, r.clone()));
            }
        }
    }
    pub(super) fn recombine(&mut self, routes: &mut Routes, d: &Dist, s: &mut Search) {
        self.rounds += 1;
        if !self.rounds.is_multiple_of(32) || routes.len() < 2 || s.done() {
            return;
        }
        let center = routes[(self.rounds / 32) % routes.len()][0];
        let mut order: Vec<_> = (0..routes.len()).collect();
        order.sort_by_key(|&i| routes[i].iter().map(|&v| d[center][v]).min().unwrap());
        let mut bit = vec![0u128; d.len()];
        let mut used = vec![false; routes.len()];
        let mut n = 0;
        let mut original = 0;
        for &i in order.iter().take(8) {
            if n + routes[i].len() > 120 {
                break;
            }
            used[i] = true;
            for &v in &routes[i] {
                bit[v] = 1 << n;
                n += 1;
            }
            original += (0..=routes[i].len())
                .map(|k| {
                    let (a, b) = edge(&routes[i], k);
                    d[a][b]
                })
                .sum::<i32>();
        }
        let mut cover = Cover {
            columns: vec![],
            by_stop: vec![vec![]; n],
            dual: vec![i32::MAX; n],
            best: original,
            choice: vec![],
            nodes: 1500,
        };
        for (cost, r) in self.cols.values() {
            if r.iter().any(|&v| bit[v] == 0) {
                continue;
            }
            let mask = r.iter().fold(0, |m, &v| m | bit[v]);
            let idx = cover.columns.len();
            cover.columns.push((mask, *cost, r));
            for &v in r {
                let j = bit[v].trailing_zeros() as usize;
                cover.by_stop[j].push(idx);
                cover.dual[j] = cover.dual[j].min(cost / r.len() as i32);
            }
        }
        for list in &mut cover.by_stop {
            list.sort_by_key(|&i| {
                let (_, cost, r) = cover.columns[i];
                cost / r.len() as i32
            });
        }
        cover.branch((1 << n) - 1, 0, &mut vec![], s);
        if !cover.choice.is_empty() {
            let mut idx = 0;
            routes.retain(|_| {
                idx += 1;
                !used[idx - 1]
            });
            routes.extend(cover.choice.iter().map(|&i| cover.columns[i].2.clone()));
        }
        if self.cols.len() > 1500 {
            self.cols.clear();
        }
    }
}
