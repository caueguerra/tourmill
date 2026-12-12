//! First invocation in a fresh process followed by warm calls. No research data.
use std::time::Instant;
use tourmill_sdk::{solve, Budget, Capacity, Customer};

const MOVES: u64 = 2000;
const SEED: u64 = 7301;
fn main() {
    let mode = std::env::args().nth(1).expect("core or sdk");
    let p = Capacity {
        depot: (0, 0),
        capacity: 10,
        customers: (1..=18)
            .map(|i| Customer {
                id: (100 + 7 * i) as u32,
                xy: ((37 * i + 13) % 83 - 41, (19 * i * i + 5) % 79 - 39),
                demand: (1 + i % 3) as usize,
            })
            .collect(),
    };
    let native = tourmill::Problem {
        capacity: p.capacity as i32,
        demand: std::iter::once(0)
            .chain(p.customers.iter().map(|c| c.demand as i32))
            .collect(),
        xy: std::iter::once(p.depot)
            .chain(p.customers.iter().map(|c| c.xy))
            .collect(),
    };
    let mut times = Vec::new();
    let mut cost = None;
    for _ in 0..=101 {
        let clock = Instant::now();
        let (elapsed, distance, routes) = match mode.as_str() {
            "core" => {
                let r = tourmill::observed(&native, SEED, tourmill::Budget::Moves(MOVES));
                (clock.elapsed(), r.cost, r.routes)
            }
            "sdk" => {
                let s = solve(&p, SEED, Budget::Moves(MOVES)).unwrap();
                let elapsed = clock.elapsed();
                let routes = s
                    .routes
                    .iter()
                    .map(|r| {
                        assert_eq!(r.ids[0], 0);
                        assert_eq!(r.ids.last(), Some(&0));
                        r.ids[1..r.ids.len() - 1]
                            .iter()
                            .map(|&id| 1 + p.customers.iter().position(|c| c.id == id).unwrap())
                            .collect()
                    })
                    .collect();
                (elapsed, s.distance as i32, routes)
            }
            _ => panic!("core or sdk"),
        };
        // Common independent audit outside both clocks.
        let mut seen = routes.concat();
        seen.sort_unstable();
        assert_eq!(seen, (1..=18).collect::<Vec<_>>());
        let mut total = 0;
        for r in routes {
            assert!(
                !r.is_empty()
                    && r.iter().map(|&i| native.demand[i]).sum::<i32>() <= native.capacity
            );
            let mut last = (0, 0);
            for i in r.into_iter().chain([0]) {
                let xy = native.xy[i];
                total += f64::from((last.0 - xy.0).pow(2) + (last.1 - xy.1).pow(2))
                    .sqrt()
                    .round() as i32;
                last = xy;
            }
        }
        assert_eq!(distance, total);
        assert_eq!(*cost.get_or_insert(total), total);
        times.push(elapsed.as_nanos());
    }
    println!("{{\"cost\":{},\"ns\":{:?}}}", cost.unwrap(), times);
}
