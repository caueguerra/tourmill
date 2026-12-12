use super::*;

// Place commitments and work without a usable quote first. Do not consume
// a reservation until all vehicle alternatives have been compared.
pub(super) fn choose(m: &Model, q: &Market, percent: i64) -> Answer {
    let mut pending = m.state.new.clone();
    pending.sort_by_key(|&v| {
        (
            !q.offers[v].must,
            q.feasible(m, v),
            m.state.jobs[v].due as i64,
        )
    });
    let mut plan = m.state.plan.clone();
    let mut internal = vec![];
    let mut external = vec![];
    let mut declined = vec![];
    for v in pending {
        let o = q.offers[v];
        let options = m.slots(&mut plan, v);
        let best = options
            .into_iter()
            .map(|s| {
                let (d, end) = m.route(s.i, &plan[s.i]).unwrap();
                (q.truck(d + s.extra, s.finish) - q.truck(d, end), s)
            })
            .min_by(|a, b| a.0.total_cmp(&b.0));
        let outside = external.len() < q.slots
            && q.feasible(m, v)
            && (o.must || o.fee <= o.margin + o.penalty);
        if let Some((_, s)) =
            best.filter(|(cost, _)| !outside || cost * 100. <= (percent * o.fee) as f64)
        {
            s.put(&mut plan, v);
            internal.push(v);
        } else if outside {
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
