use super::*;

// Branch over a short contiguous interval. The labels on either side are
// frozen. Every full permutation must catch the latest feasible exit.
struct Window<'a, 'p> {
    m: &'a Model<'p>,
    s: &'a mut Search,
    next: usize,
    due: f64,
    cost: f64,
    order: Route,
}
impl Window<'_, '_> {
    fn visit(&mut self, r: &mut [usize], pos: usize, prev: usize, clock: f64, cost: f64) {
        if pos == r.len() {
            let c = self.m.d[prev][self.next];
            if cost + c + EPS < self.cost && clock + c <= self.due + EPS {
                self.cost = cost + c;
                self.order.copy_from_slice(r);
            }
            return;
        }
        for j in pos..r.len() {
            if !self.s.tick() {
                return;
            }
            let v = r[j];
            let edge = self.m.d[prev][v];
            let node = &self.m.p.stops[v];
            let start = (clock + edge).max(node.open);
            if start > node.close + EPS || cost + edge + self.m.d[v][self.next] >= self.cost - EPS {
                continue;
            }
            r.swap(pos, j);
            self.visit(r, pos + 1, v, start + node.service, cost + edge);
            r.swap(pos, j);
        }
    }
}
pub(super) fn polish(m: &Model, s: &mut Search, plan: &mut Plan) {
    for r in plan {
        for lo in (0..r.len().saturating_sub(3)).step_by(3) {
            if s.done() {
                return;
            }
            let hi = (lo + 7).min(r.len());
            let prev = if lo == 0 { 0 } else { r[lo - 1] };
            let next = r.get(hi).copied().unwrap_or(0);
            let labels = m.labels(r);
            let order = r[lo..hi].to_vec();
            let mut last = prev;
            let mut cost = 0.;
            for &v in order.iter().chain(&[next]) {
                cost += m.d[last][v];
                last = v;
            }
            let mut w = Window {
                m,
                s,
                next,
                due: labels.latest[hi],
                cost,
                order,
            };
            w.visit(&mut r[lo..hi], 0, prev, labels.depart[lo], 0.);
            r[lo..hi].copy_from_slice(&w.order);
        }
    }
}
