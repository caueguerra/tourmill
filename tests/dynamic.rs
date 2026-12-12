use std::time::Duration;
use tourmill::dynamic::{solve, Request, Snapshot, Truck};

fn request(x: f64, demand: usize, release: f64) -> Request {
    Request {
        x,
        y: 0.,
        release,
        open: release,
        due: 100.,
        service: 1.,
        demand,
    }
}

fn snapshot() -> Snapshot {
    Snapshot {
        now: 5.,
        close: 100.,
        reload: 6.,
        capacity: 2,
        jobs: vec![
            request(0., 0, 0.),
            request(10., 1, 0.),
            request(15., 1, 0.),
            request(12., 1, 5.),
        ],
        trucks: vec![Truck {
            node: 1,
            available: 10.,
            load: 2,
            lock: 1,
            until: 10.,
            onboard: vec![1, 2],
        }],
        new: vec![3],
        canceled: vec![1],
        plan: vec![vec![vec![2]]],
    }
}

#[test]
fn expired_budget_returns_complete_fallback() {
    for mode in [true, false] {
        let state = snapshot();
        let result = solve(&state, 77, Duration::ZERO, mode);
        assert_eq!(result.plan, state.plan);
        assert_eq!(result.rejected, state.new);
        assert!(result.accepted.is_empty());
    }
}

#[test]
fn canceled_cargo_never_becomes_a_free_pickup_slot() {
    let mut state = snapshot();
    // The truck must reach 10, serve 15, return, reload, then deliver at 12.
    // Earliest arrival = 10 + 5 + 1 + 15 + 6 + 12 = 49.
    for mode in [true, false] {
        state.jobs[3].due = 48.;
        let no = solve(&state, 77, Duration::from_millis(100), mode);
        assert_eq!(no.rejected, vec![3]);
        assert_eq!(no.plan, state.plan);
        state.jobs[3].due = 49.;
        let yes = solve(&state, 77, Duration::from_millis(100), mode);
        assert_eq!(yes.plan, vec![vec![vec![2], vec![3]]]);
        assert_eq!(yes.accepted, vec![3]);
    }
}
