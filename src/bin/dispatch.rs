//! Independent entry point. Numeric snapshot in, future trip manifests out.
use std::io::{self, Read, Write};
use std::time::{Duration, Instant};
use tourmill::dynamic::{self, Request, Snapshot, Truck};

struct Input<'a>(std::str::SplitWhitespace<'a>);
impl Input<'_> {
    fn n(&mut self) -> usize {
        self.0.next().unwrap().parse().unwrap()
    }
    fn f(&mut self) -> f64 {
        self.0.next().unwrap().parse().unwrap()
    }
    fn list(&mut self) -> Vec<usize> {
        (0..self.n()).map(|_| self.n()).collect()
    }
}
fn main() {
    let control = match std::env::args().nth(1).as_deref() {
        Some("replan") => true,
        Some("policy") => false,
        _ => panic!("dispatch policy|replan"),
    };
    let mut buf = String::new();
    io::stdin().read_to_string(&mut buf).unwrap();
    let mut input = Input(buf.split_whitespace());
    let seed = input.n() as u64;
    let now = input.f();
    let close = input.f();
    let reload = input.f();
    let capacity = input.n();
    let fleet = input.n();
    let jobs = (0..input.n())
        .map(|_| Request {
            x: input.f(),
            y: input.f(),
            release: input.f(),
            open: input.f(),
            due: input.f(),
            service: input.f(),
            demand: input.n(),
        })
        .collect();
    let new = input.list();
    let canceled = input.list();
    let mut trucks = vec![];
    let mut plan = vec![];
    for _ in 0..fleet {
        trucks.push(Truck {
            node: input.n(),
            available: input.f(),
            load: input.n(),
            lock: input.n(),
            until: input.f(),
            onboard: input.list(),
        });
        plan.push((0..input.n()).map(|_| input.list()).collect());
    }
    assert!(input.0.next().is_none());
    let state = Snapshot {
        now,
        close,
        reload,
        capacity,
        jobs,
        new,
        canceled,
        trucks,
        plan,
    };
    println!("READY");
    io::stdout().flush().unwrap();
    let start = Instant::now();
    let answer = dynamic::solve(&state, seed, Duration::from_millis(100), control);
    let elapsed = start.elapsed().as_nanos();
    println!("{elapsed}");
    for (marker, ids) in [("A", answer.accepted), ("R", answer.rejected)] {
        print!("{marker}");
        for v in ids {
            print!(" {v}");
        }
        println!();
    }
    for (i, trips) in answer.plan.into_iter().enumerate() {
        print!("{i} {}", trips.len());
        for r in trips {
            print!(" {}", r.len());
            for v in r {
                print!(" {v}");
            }
        }
        println!();
    }
    println!("END");
}
