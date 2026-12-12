use tourmill_sdk::*;

fn timed() -> Timed {
    Timed {
        depot: (0., 0.),
        open: 0.,
        close: 20.,
        capacity: 3,
        fleet: 1,
        stops: vec![Stop {
            id: 7,
            xy: (1., 1.),
            demand: 2,
            ready: 5.,
            due: 5.,
            service: 3.,
        }],
    }
}
#[test]
fn shared_objectives_and_deadlines() {
    for row in include_str!("parity.csv").lines().skip(1) {
        let a: Vec<f64> = row.split(',').map(|v| v.parse().unwrap()).collect();
        let id = a[0] as u32;
        let demand = a[3] as usize;
        let p = Capacity {
            depot: (0, 0),
            capacity: 3,
            customers: vec![Customer {
                id,
                xy: (a[1] as i32, a[2] as i32),
                demand,
            }],
        };
        let c = solve(&p, 7, Budget::Moves(500)).unwrap();
        assert_eq!(c.routes[0].ids, [0, id, 0]);
        assert_eq!(c.distance, a[7]);
        assert!(c.routes[0].schedule.is_none());
        let mut p = timed();
        p.stops[0] = Stop {
            id,
            xy: (a[1], a[2]),
            demand,
            ready: a[4],
            due: a[5],
            service: a[6],
        };
        let t = solve_timed(&p, 7, 75).unwrap();
        assert_eq!(t.fleet, 1);
        let r = &t.routes[0];
        assert_eq!(r.ids, [0, id, 0]);
        assert_eq!(r.load, demand);
        assert!((t.distance - a[8]).abs() < 1e-10);
        let v = &r.schedule.as_ref().unwrap()[1];
        assert_eq!(v.start, a[5]);
        assert_eq!(v.departure, a[5] + a[6]);
        assert_eq!(v.slack, 0.);
        assert!((v.wait - (a[4] - a[8] / 2.)).abs() < 1e-10);
    }
}
#[test]
fn capacity_coverage_and_replay() {
    let mut p = Capacity {
        depot: (0, 0),
        capacity: 2,
        customers: (1..=5)
            .map(|id| Customer {
                id,
                xy: (id as i32, 1),
                demand: 1,
            })
            .collect(),
    };
    let run = || solve(&p, 8, Budget::Moves(5000)).unwrap();
    let a = run();
    assert_eq!(a.distance, run().distance);
    let mut ids = vec![];
    for r in a.routes {
        assert!(r.load <= 2);
        ids.extend_from_slice(&r.ids[1..r.ids.len() - 1]);
    }
    ids.sort();
    assert_eq!(ids, [1, 2, 3, 4, 5]);
    p.customers[0].id = 2;
    assert!(solve(&p, 1, Budget::Moves(1)).is_err());
    p.customers[0].id = 1;
    p.customers[0].xy.0 = i32::MIN;
    assert!(solve(&p, 1, Budget::Moves(1)).is_err());
    p.customers[0].xy = (0, 0);
    p.capacity = usize::MAX;
    assert!(solve(&p, 1, Budget::Moves(1)).is_err());
    p.capacity = 2;
    p.customers
        .resize(MAX_CUSTOMERS + 1, p.customers[0].clone());
    assert!(solve(&p, 1, Budget::Moves(1)).is_err());
}
#[test]
fn bad_dimensions_and_clocks() {
    let p = timed();
    assert_eq!(solve_timed(&p, 1, 30).unwrap_err(), Error::Timeout);
    assert!(matches!(
        solve_timed(&p, 1, u64::MAX),
        Err(Error::Invalid(_))
    ));
    for v in [f64::NAN, f64::INFINITY, f64::MAX, -1., 6.] {
        let mut q = p.clone();
        q.stops[0].ready = v;
        assert!(matches!(solve_timed(&q, 1, 100), Err(Error::Invalid(_))));
    }
    let mut q = p.clone();
    q.close = 9.;
    assert_eq!(solve_timed(&q, 1, 100).unwrap_err(), Error::NoIncumbent);
    for n in [0, usize::MAX] {
        q.fleet = n;
        assert!(matches!(solve_timed(&q, 1, 100), Err(Error::Invalid(_))));
    }
    q = p.clone();
    q.stops.clear();
    assert!(solve_timed(&q, 1, 100).is_err());
}
fn snapshot() -> Snapshot {
    let request = |id, x, release, due| Request {
        release,
        stop: Stop {
            id,
            xy: (x, 0.),
            ready: release,
            due,
            demand: 1,
            service: 1.,
        },
    };
    Snapshot {
        now: 8.,
        depot: (0., 0.),
        close: 70.,
        reload: 6.,
        capacity: 2,
        jobs: vec![
            request(41, 8., 5., 50.),
            request(93, 3., 8., 30.),
            request(11, 3., 8., 29.),
        ],
        trucks: vec![Truck {
            node: 41,
            ready: 13.,
            lock: Lock::Travel,
            onboard: vec![41],
            trips: vec![vec![]],
        }],
        pending: vec![],
        new: vec![93, 11],
        canceled: vec![41],
    }
}
#[test]
fn canceled_cargo_return_and_reload() {
    let mut s = snapshot();
    let d = decide(&s, 8, 100).unwrap();
    assert_eq!(d.accepted, [93]);
    assert_eq!(d.rejected, [11]);
    assert_eq!(d.plan[0], [vec![], vec![93]]);
    assert_eq!(d.loads, [1]);
    assert_eq!(d.distance, 14.);
    s.trucks[0].node = 0;
    s.trucks[0].ready = 21.;
    assert_eq!(decide(&s, 8, 100).unwrap().accepted, [93]);
    s.trucks[0].ready = 22.;
    assert!(decide(&s, 8, 100).unwrap().accepted.is_empty());
}
#[test]
fn commitments_and_transfers() {
    let mut s = snapshot();
    s.canceled.clear();
    s.pending.push(41);
    s.trucks[0].trips[0].push(41);
    s.trucks.push(Truck {
        node: 0,
        ready: 8.,
        lock: Lock::None,
        onboard: vec![],
        trips: vec![vec![]],
    });
    let d = decide(&s, 8, 100).unwrap();
    assert_eq!(d.plan[0][0], [41]);
    for change in [
        (|s: &mut Snapshot| {
            s.trucks[0].trips[0].clear();
            s.trucks[1].trips.push(vec![41]);
        }) as fn(&mut Snapshot),
        |s| s.trucks[0].trips[0].clear(),
        |s| s.trucks[0].onboard.push(41),
        |s| s.new.push(93),
        |s| s.new[0] = 99,
        |s| s.canceled.push(41),
        |s| s.trucks[0].ready = 7.,
        |s| s.trucks[0].ready = 12.,
        |s| s.trucks[0].onboard.push(11),
        |s| s.trucks[0].trips = vec![vec![]; MAX_JOBS + 2],
        |s| s.trucks[0].trips.push(vec![93]),
        |s| s.trucks[0].node = 0,
        |s| s.trucks[0].lock = Lock::Service,
        |s| s.jobs[1].release = 9.,
        |s| s.trucks[1].trips.clear(),
        |s| s.trucks[1].trips.push(vec![]),
        |s| s.trucks[0].trips[0].push(41),
        |s| s.trucks[0].trips[0].push(0),
    ] {
        let mut bad = s.clone();
        change(&mut bad);
        assert!(
            matches!(decide(&bad, 1, 100), Err(Error::Invalid(_))),
            "{bad:?}"
        );
    }
    s.pending.clear();
    s.jobs[0].stop.xy = (2., 0.);
    s.trucks[0] = Truck {
        node: 41,
        ready: 8.5,
        lock: Lock::Service,
        onboard: vec![],
        trips: vec![vec![]],
    };
    assert!(decide(&s, 8, 100).is_ok());
}

#[test]
fn policy_can_decline_a_feasible_isolated_trip() {
    // The comparison control admits this feasible delivery. The policy reserves
    // capacity for later offers rather than spending 91 minutes on a singleton.
    let mut s = snapshot();
    s.close = 240.;
    s.trucks[0] = Truck {
        node: 0,
        ready: 8.,
        lock: Lock::None,
        onboard: vec![],
        trips: vec![vec![]],
    };
    s.jobs.truncate(1);
    s.jobs[0].release = 8.;
    s.jobs[0].stop.xy = (45., 0.);
    s.jobs[0].stop.due = 100.;
    s.new = vec![41];
    s.canceled.clear();
    assert_eq!(decide(&s, 7, 100).unwrap().rejected, [41]);
    s.close = 120.;
    assert_eq!(decide(&s, 7, 100).unwrap().accepted, [41]);
}
