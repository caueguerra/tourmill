use std::io::{self, Read, Write};
use std::time::{Duration, Instant};
use tourmill::vrptw::{self, Instance, Stop};

pub fn run() {
    let mode = std::env::args().nth(2).expect("vrptw SEED");
    let mut data = String::new();
    io::stdin().read_to_string(&mut data).unwrap();
    let mut tokens = data.split_whitespace().map(|v| v.parse::<usize>().unwrap());
    let mut next = || tokens.next().expect("incomplete problem");
    let fleet = next();
    let capacity = next();
    let n = next();
    let stops = (0..n)
        .map(|_| Stop {
            x: next() as f64,
            y: next() as f64,
            q: next(),
            open: next() as f64,
            close: next() as f64,
            service: next() as f64,
        })
        .collect();
    let instance = Instance {
        fleet,
        capacity,
        stops,
    };
    if mode == "probe" {
        let route: Vec<_> = tokens.collect();
        for (v, i, ok) in vrptw::probe(&instance, &route) {
            println!("{v} {i} {}", u8::from(ok));
        }
        return;
    }
    assert!(tokens.next().is_none());
    let seed = mode.parse().unwrap();
    println!("READY");
    io::stdout().flush().unwrap();
    let start = Instant::now();
    let answer = vrptw::solve(&instance, seed, Duration::from_millis(1000));
    let elapsed = start.elapsed().as_nanos();
    let report = answer.expect("no feasible incumbent");
    println!("{elapsed} {} {} -1", report.first.as_nanos(), report.moves);
    for r in report.routes {
        print!("0");
        for v in r {
            print!(" {v}");
        }
        println!(" 0");
    }
    println!("END");
}
