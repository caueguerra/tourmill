use tourmill::{solve, Budget, Problem};

#[test]
fn phase_boundaries_and_infeasible_trials_do_not_escape() {
    for capacity in [7, 13, 40] {
        let p = Problem {
            capacity,
            xy: (0..32).map(|i| (i * 43 % 97, i * i % 61)).collect(),
            demand: std::iter::once(0)
                .chain((1..32).map(|i| i % 7 + 1))
                .collect(),
        };
        for seed in [3, 29] {
            for cap in [0, 11, 496, 2037, 31000, 300000] {
                let replay = || solve(&p, seed, Budget::Moves(cap));
                let (routes, count) = replay();
                assert_eq!(replay(), (routes.clone(), count));
                assert!(count <= cap);
                let mut ids = routes.concat();
                ids.sort_unstable();
                assert_eq!(ids, (1..32).collect::<Vec<_>>());
                for route in routes {
                    assert!(!route.is_empty());
                    assert!(route.iter().map(|&v| p.demand[v]).sum::<i32>() <= capacity);
                }
            }
        }
    }
}
