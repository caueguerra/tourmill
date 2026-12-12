//! Local Tourmill release candidate. All requests are borrowed, all results owned.
//! Depot ID 0 is implicit in inputs and explicit in static results.
//!
//! ```
//! use tourmill_sdk::{solve, Capacity, Customer, Budget};
//! let p = Capacity { depot: (0, 0), capacity: 3, customers: vec![
//!     Customer { id: 42, xy: (3, 4), demand: 2 },
//! ]};
//! let result = solve(&p, 1, Budget::Moves(500))?;
//! assert_eq!(result.routes[0].ids, [0, 42, 0]);
//! assert_eq!(result.distance, 10.0);
//! # Ok::<(), tourmill_sdk::Error>(())
//! ```
use std::collections::HashSet;
use std::time::{Duration, Instant};
use tourmill::vrptw;

mod dispatch;
pub use dispatch::*;

/// Stable customer ID, never used as a vector index. Zero is reserved.
pub type Id = u32;
/// RC limits (excluding depot). These bound matrices, savings and cubic squeeze candidates.
pub const MAX_CUSTOMERS: usize = 256;
/// Maximum timed customers or vehicles.
pub const MAX_TIMED: usize = 100;
const EPS: f64 = 1e-9;

/// A failed call never returns a partial schedule.
#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    /// Malformed or unsupported request.
    Invalid(&'static str),
    /// No timed incumbent by the observed search cutoff.
    Timeout,
    /// Construction failed before that cutoff; not a proof of infeasibility.
    NoIncumbent,
    /// Native result failed independent replay.
    Verification(&'static str),
    /// A native unwind was intercepted.
    Internal,
}
impl std::fmt::Display for Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::Invalid(s) => write!(f, "invalid input: {s}"),
            Self::Timeout => f.write_str("search cutoff reached without an incumbent"),
            Self::NoIncumbent => f.write_str("no feasible incumbent found"),
            Self::Verification(s) => write!(f, "output verification failed: {s}"),
            Self::Internal => f.write_str("native solver failed"),
        }
    }
}
impl std::error::Error for Error {}
type Result<T> = std::result::Result<T, Error>;
fn require(ok: bool, reason: &'static str) -> Result<()> {
    if ok {
        Ok(())
    } else {
        Err(Error::Invalid(reason))
    }
}
fn checked<T>(f: impl FnOnce() -> Result<T> + std::panic::UnwindSafe) -> Result<T> {
    std::panic::catch_unwind(f).map_err(|_| Error::Internal)?
}
fn wall(ms: u64) -> Result<Duration> {
    require((1..=10_000).contains(&ms), "budget_ms must be 1..10000")?;
    Ok(Duration::from_millis(ms))
}
fn capacity(q: usize) -> Result<()> {
    require((1..=5000).contains(&q), "capacity must be 1..5000")
}
fn point((x, y): (f64, f64)) -> Result<()> {
    require(
        x.abs() <= 10_000. && y.abs() <= 10_000.,
        "coordinates must be finite within ±10000",
    )
}
fn time(t: f64) -> bool {
    (0.0..=1_000_000.).contains(&t)
}
fn edge(a: (f64, f64), b: (f64, f64)) -> f64 {
    (a.0 - b.0).hypot(a.1 - b.1)
}

/// Capacity-only search. Wall time is nominal, not a hard deadline.
#[derive(Debug, Clone, Copy)]
pub enum Budget {
    /// Milliseconds (1..=10000).
    WallMs(u64),
    /// Replay with a fixed move limit (0..=10000000), not timed search.
    Moves(u64),
}
/// Positive delivery demand and integer Cartesian coordinates.
#[derive(Clone, Debug)]
pub struct Customer {
    pub id: Id,
    pub xy: (i32, i32),
    pub demand: usize,
}
/// Free homogeneous fleet; minimize the sum of individually rounded edges.
#[derive(Clone, Debug)]
pub struct Capacity {
    pub depot: (i32, i32),
    pub capacity: usize,
    pub customers: Vec<Customer>,
}
/// Customer with an inclusive service-start window, times in minutes.
#[derive(Clone, Debug)]
pub struct Stop {
    pub id: Id,
    pub xy: (f64, f64),
    pub demand: usize,
    pub ready: f64,
    pub due: f64,
    pub service: f64,
}
impl Stop {
    fn validate(&self, cap: usize) -> Result<()> {
        point(self.xy)?;
        require(
            self.id != 0 && (1..=cap).contains(&self.demand),
            "invalid ID or demand",
        )?;
        require(
            time(self.ready) && time(self.due) && self.ready <= self.due && time(self.service),
            "invalid service window or duration",
        )
    }
}
/// Bounded fleet; vehicles first, then unrounded distance. Unit speed.
#[derive(Clone, Debug)]
pub struct Timed {
    pub depot: (f64, f64),
    pub open: f64,
    pub close: f64,
    pub capacity: usize,
    pub fleet: usize,
    pub stops: Vec<Stop>,
}
/// One schedule entry, aligned with `Route::ids`. Slack is local due minus start.
#[derive(Debug, Clone)]
pub struct Visit {
    pub arrival: f64,
    pub start: f64,
    pub wait: f64,
    pub departure: f64,
    pub slack: f64,
}
/// Nonempty delivery run with both depot endpoints. No schedule for capacity-only.
#[derive(Debug, Clone)]
pub struct Route {
    pub ids: Vec<Id>,
    pub load: usize,
    pub distance: f64,
    pub schedule: Option<Vec<Visit>>,
}
/// Independently replayed solution. Elapsed includes SDK conversion and verification.
#[derive(Debug, Clone)]
pub struct Solution {
    pub routes: Vec<Route>,
    pub distance: f64,
    pub fleet: usize,
    pub elapsed: Duration,
}

/// Solve a capacity-only problem. Seed is passed unchanged to the native RNG.
pub fn solve(p: &Capacity, seed: u64, budget: Budget) -> Result<Solution> {
    checked(|| {
        let start = Instant::now();
        let budget = match budget {
            Budget::Moves(n) => {
                require(n <= 10_000_000, "move limit too large")?;
                tourmill::Budget::Moves(n)
            }
            Budget::WallMs(ms) => tourmill::Budget::Wall(wall(ms)?),
        };
        capacity(p.capacity)?;
        require(
            (1..=MAX_CUSTOMERS).contains(&p.customers.len()),
            "expected 1..256 customers",
        )?;
        // i32 core: <=512 edges of <=28285, n*capacity <=1.28M. Even the
        // initial cost/(routes*capacity) penalty times 12 softened demands
        // fits i32; subsequent increases are capped at 1000.
        let mut ids = HashSet::new();
        let mut xy = vec![p.depot];
        let mut demand = vec![0];
        for c in &p.customers {
            require(c.id != 0 && ids.insert(c.id), "zero or duplicate ID")?;
            require((1..=p.capacity).contains(&c.demand), "invalid demand")?;
            xy.push(c.xy);
            demand.push(c.demand as i32);
        }
        for &(x, y) in &xy {
            point((x.into(), y.into()))?;
        }
        let native = tourmill::Problem {
            capacity: p.capacity as i32,
            demand,
            xy,
        };
        let r = tourmill::observed(&native, seed, budget);
        let mut solution = verify(Static::Capacity(p), &r.routes)?;
        if solution.distance != f64::from(r.cost) {
            return Err(Error::Verification("rounded cost mismatch"));
        }
        solution.elapsed = start.elapsed();
        Ok(solution)
    })
}

/// Solve with service-start windows and depot return. No deterministic timed replay.
pub fn solve_timed(p: &Timed, seed: u64, budget_ms: u64) -> Result<Solution> {
    checked(|| {
        let start = Instant::now();
        let budget = wall(budget_ms)?;
        require(
            (1..=MAX_TIMED).contains(&p.stops.len()) && (1..=MAX_TIMED).contains(&p.fleet),
            "expected 1..100 stops and vehicles",
        )?;
        capacity(p.capacity)?;
        point(p.depot)?;
        require(
            time(p.open) && time(p.close) && p.open <= p.close,
            "invalid depot window",
        )?;
        let mut ids = HashSet::new();
        let mut stops = vec![vrptw::Stop {
            x: p.depot.0,
            y: p.depot.1,
            q: 0,
            open: p.open,
            close: p.close,
            service: 0.,
        }];
        for c in &p.stops {
            c.validate(p.capacity)?;
            require(ids.insert(c.id), "duplicate ID")?;
            stops.push(vrptw::Stop {
                x: c.xy.0,
                y: c.xy.1,
                q: c.demand,
                open: c.ready,
                close: c.due,
                service: c.service,
            });
        }
        require(
            p.stops.iter().map(|c| c.demand).sum::<usize>() <= p.fleet * p.capacity,
            "insufficient fleet capacity",
        )?;
        let native = vrptw::Instance {
            fleet: p.fleet,
            capacity: p.capacity,
            stops,
        };
        let clock = Instant::now();
        let Some(r) = vrptw::solve(&native, seed, budget) else {
            return Err(
                if clock.elapsed() >= budget.saturating_sub(Duration::from_millis(30)) {
                    Error::Timeout
                } else {
                    Error::NoIncumbent
                },
            );
        };
        let mut solution = verify(Static::Timed(p), &r.routes)?;
        solution.elapsed = start.elapsed();
        Ok(solution)
    })
}

enum Static<'a> {
    Capacity(&'a Capacity),
    Timed(&'a Timed),
}
fn verify(p: Static<'_>, routes: &[Vec<usize>]) -> Result<Solution> {
    use Error::Verification as Bad;
    let (n, cap, fleet, depot, open, close) = match p {
        Static::Capacity(c) => (
            c.customers.len(),
            c.capacity,
            c.customers.len(),
            (c.depot.0.into(), c.depot.1.into()),
            0.,
            0.,
        ),
        Static::Timed(t) => (t.stops.len(), t.capacity, t.fleet, t.depot, t.open, t.close),
    };
    if routes.len() > fleet {
        return Err(Bad("fleet exceeded"));
    }
    let mut seen = HashSet::new();
    let mut out = Vec::new();
    for r in routes {
        if r.is_empty() {
            return Err(Bad("empty route"));
        }
        let mut route = Route {
            ids: vec![0],
            load: 0,
            distance: 0.,
            schedule: matches!(p, Static::Timed(_)).then(|| {
                vec![Visit {
                    arrival: open,
                    start: open,
                    wait: 0.,
                    departure: open,
                    slack: close - open,
                }]
            }),
        };
        let mut prev = depot;
        let mut clock = open;
        for &i in r {
            if i == 0 || i > n || !seen.insert(i) {
                return Err(Bad("unknown or repeated stop"));
            }
            let (id, xy, q) = match p {
                Static::Capacity(c) => {
                    let v = &c.customers[i - 1];
                    let xy = (v.xy.0.into(), v.xy.1.into());
                    route.distance += edge(prev, xy).round();
                    (v.id, xy, v.demand)
                }
                Static::Timed(t) => {
                    let v = &t.stops[i - 1];
                    let d = edge(prev, v.xy);
                    route.distance += d;
                    let arrival = clock + d;
                    let start = arrival.max(v.ready);
                    if start > v.due + EPS {
                        return Err(Bad("late service"));
                    }
                    clock = start + v.service;
                    route
                        .schedule
                        .as_mut()
                        .ok_or(Bad("missing schedule"))?
                        .push(Visit {
                            arrival,
                            start,
                            wait: start - arrival,
                            departure: clock,
                            slack: (v.due - start).max(0.),
                        });
                    (v.id, v.xy, v.demand)
                }
            };
            route.ids.push(id);
            route.load += q;
            if route.load > cap {
                return Err(Bad("overload"));
            }
            prev = xy;
        }
        route.ids.push(0);
        let back = edge(prev, depot);
        if let Some(visits) = &mut route.schedule {
            route.distance += back;
            clock += back;
            if clock > close + EPS {
                return Err(Bad("late return"));
            }
            visits.push(Visit {
                arrival: clock,
                start: clock,
                wait: 0.,
                departure: clock,
                slack: (close - clock).max(0.),
            });
        } else {
            route.distance += back.round();
        }
        out.push(route);
    }
    if seen.len() != n {
        return Err(Bad("missing customer"));
    }
    Ok(Solution {
        distance: out.iter().map(|r| r.distance).sum(),
        fleet: out.len(),
        routes: out,
        elapsed: Duration::ZERO,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reject_corrupt_routes() {
        let mut p = Timed {
            depot: (0., 0.),
            open: 0.,
            close: 10.,
            capacity: 2,
            fleet: 2,
            stops: (1..=2)
                .map(|id| Stop {
                    id,
                    xy: (3., 0.),
                    demand: 1,
                    ready: 0.,
                    due: 5.,
                    service: 1.,
                })
                .collect(),
        };
        for routes in [
            vec![vec![1]],
            vec![vec![1, 1]],
            vec![vec![0, 2]],
            vec![vec![1, 3]],
            vec![vec![], vec![1, 2]],
        ] {
            assert!(matches!(
                verify(Static::Timed(&p), &routes),
                Err(Error::Verification(_))
            ));
        }
        let routes = [vec![1, 2]];
        assert!(verify(Static::Timed(&p), &routes).is_ok());
        p.capacity = 1;
        assert!(verify(Static::Timed(&p), &routes).is_err());
        p.capacity = 2;
        p.close = 7.;
        assert!(verify(Static::Timed(&p), &routes).is_err());
        p.close = 10.;
        p.stops[1].due = 3.;
        assert!(verify(Static::Timed(&p), &routes).is_err());
    }
}
