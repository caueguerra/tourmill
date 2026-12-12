//! Isolated economic dispatch caller. Price inputs are cents, time is minutes.
include!(concat!(env!("OUT_DIR"), "/control.rs"));
#[path = "../road/candidate.rs"]
mod candidate;
#[path = "../economics/controls.rs"]
mod controls;
#[path = "../economics/search.rs"]
mod economic;
mod hybrid;
mod search;
use controls::*;
use std::io::{self, Read, Write};

struct Input<'a>(std::str::SplitWhitespace<'a>);
impl Input<'_> {
    fn next<T: std::str::FromStr>(&mut self) -> T {
        self.0.next().unwrap().parse().ok().unwrap()
    }
    fn list(&mut self) -> Trip {
        (0..self.next::<usize>()).map(|_| self.next()).collect()
    }
}

#[derive(Default)]
struct Recent {
    offered: usize,
    declined: usize,
    low_offered: usize,
    low_declined: usize,
}

fn parse(buf: &[u8]) -> (Snapshot, Market, u64, Recent) {
    let (line, raw) = buf.split_at(buf.iter().position(|&x| x == b'\n').unwrap());
    let mut r = Input(std::str::from_utf8(line).unwrap().split_whitespace());
    let seed = r.next();
    let now = r.next();
    let close = r.next();
    let reload = r.next();
    let capacity = r.next();
    let fleet: usize = r.next();
    let n: usize = r.next();
    let jobs = (0..n)
        .map(|_| Request {
            x: r.next(),
            y: r.next(),
            release: r.next(),
            open: r.next(),
            due: r.next(),
            service: r.next(),
            demand: r.next(),
        })
        .collect();
    let new = r.list();
    let canceled = r.list();
    let mut trucks = vec![];
    let mut plan = vec![];
    for _ in 0..fleet {
        trucks.push(Truck {
            node: r.next(),
            available: r.next(),
            load: r.next(),
            lock: r.next(),
            until: r.next(),
            onboard: r.list(),
        });
        plan.push((0..r.next::<usize>()).map(|_| r.list()).collect());
    }
    let mut market = Market {
        km: r.next(),
        hour: r.next(),
        sunk: r.next(),
        churn: r.next(),
        cutoff: r.next(),
        slots: r.next(),
        offers: vec![Offer::default(); n],
    };
    for &v in &new {
        market.offers[v] = Offer {
            margin: r.next(),
            penalty: r.next(),
            must: r.next::<u8>() == 1,
            eligible: r.next::<u8>() == 1,
            fee: r.next(),
            expiry: r.next(),
            pickup: r.next(),
            start: r.next(),
            capacity: r.next(),
        };
    }
    let recent = Recent {
        offered: r.next(),
        declined: r.next(),
        low_offered: r.next(),
        low_declined: r.next(),
    };
    assert!(r.0.next().is_none());
    let (words, rest) = raw[1..].as_chunks::<4>();
    assert!(rest.is_empty() && words.len() == 2 * n * n);
    let matrix = |slice: &[[u8; 4]], scale: f64| {
        slice
            .chunks(n)
            .map(|row| {
                row.iter()
                    .map(|word| u32::from_le_bytes(*word) as f64 / scale)
                    .collect()
            })
            .collect()
    };
    let minutes = matrix(&words[..n * n], 60000.);
    let distance = matrix(&words[n * n..], 300000.);
    (
        Snapshot {
            now,
            close,
            reload,
            capacity,
            jobs,
            new,
            canceled,
            trucks,
            plan,
            minutes,
            distance,
        },
        market,
        seed,
        recent,
    )
}

fn main() {
    let mode = std::env::args().nth(1).unwrap();
    let mut buf = Vec::new();
    io::stdin().read_to_end(&mut buf).unwrap();
    println!("READY");
    io::stdout().flush().unwrap();
    let start = Instant::now();
    let (state, market, seed, recent) = parse(&buf);
    let m = Model::new(&state, start + Duration::from_millis(90));
    let answer = match mode.as_str() {
        "road" => road(&m, &market, seed),
        "myopic" => myopic(&m, &market),
        "economic" => economic::choose(&m, &market, seed),
        "hybrid75" => hybrid::choose(&m, &market, 75),
        "hybrid100" => hybrid::choose(&m, &market, 100),
        "hybrid125" => hybrid::choose(&m, &market, 125),
        "outsource" => fallback(&m, &market, state.plan.clone(), vec![]),
        "candidate" => search::choose(&m, &market, seed, &recent),
        _ => panic!("unknown mode"),
    };
    let answer = if m.done() {
        fallback(&m, &market, state.plan.clone(), vec![])
    } else {
        answer
    };
    let elapsed = start.elapsed().as_nanos();
    println!("{elapsed}");
    for (marker, ids) in [
        ("I", answer.internal),
        ("E", answer.external),
        ("D", answer.declined),
    ] {
        print!("{marker}");
        for v in ids {
            print!(" {v}");
        }
        println!();
    }
    for (i, t) in answer.plan.into_iter().enumerate() {
        print!("{i} {}", t.len());
        for r in t {
            print!(" {}", r.len());
            for v in r {
                print!(" {v}");
            }
        }
        println!();
    }
    println!("END");
}
