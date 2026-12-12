//! Wave 6 uses an isolated, dependency-free Cargo manifest to leave the root crate intact.
#![allow(unexpected_cfgs)]
#[cfg(road_compiled)]
include!(concat!(env!("OUT_DIR"), "/control.rs"));
#[cfg(road_compiled)]
#[path = "../road/candidate.rs"]
mod candidate;
#[cfg(not(road_compiled))]
fn main() {
    eprintln!("Build with cargo build --release --locked --manifest-path src/road/Cargo.toml --target-dir target/road/build");
    std::process::exit(2);
}

#[cfg(road_compiled)]
fn main() {
    use std::io::{self, Read, Write};
    let mode = std::env::args().nth(1).expect("insertion|wave5|policy");
    let mut buf = Vec::new();
    io::stdin().read_to_end(&mut buf).unwrap();
    let (a, raw) = buf.split_at(buf.iter().position(|&x| x == b'\n').unwrap());
    let mut input = std::str::from_utf8(a).unwrap().split_whitespace();
    let mut read = || input.next().unwrap().parse::<f64>().unwrap();
    let seed = read() as u64;
    let now = read();
    let close = read();
    let reload = read();
    let capacity = read() as usize;
    let fleet = read() as usize;
    let n = read() as usize;
    let jobs = (0..n)
        .map(|_| Request {
            x: read(),
            y: read(),
            release: read(),
            open: read(),
            due: read(),
            service: read(),
            demand: read() as usize,
        })
        .collect();
    let mut list = || {
        (0..read() as usize)
            .map(|_| read() as usize)
            .collect::<Trip>()
    };
    let new = list();
    let canceled = list();
    let mut trucks = vec![];
    let mut plan = vec![];
    for _ in 0..fleet {
        let node = read() as usize;
        let available = read();
        let load = read() as usize;
        let lock = read() as usize;
        let until = read();
        let onboard = (0..read() as usize).map(|_| read() as usize).collect();
        trucks.push(Truck {
            node,
            available,
            load,
            lock,
            until,
            onboard,
        });
        let trips = (0..read() as usize)
            .map(|_| (0..read() as usize).map(|_| read() as usize).collect())
            .collect();
        plan.push(trips);
    }
    assert!(input.next().is_none());
    println!("READY");
    io::stdout().flush().unwrap();
    let start = Instant::now();
    // Only the revealed square matrix is transmitted. Decoding and all
    // policy-specific copies are inside the external decision clock.
    let (words, remainder) = raw[1..].as_chunks::<4>();
    let mut bytes = words.iter();
    let mut matrix = |scale: f64| {
        (0..n)
            .map(|_| {
                (0..n)
                    .map(|_| {
                        let v = u32::from_le_bytes(*bytes.next().unwrap());
                        assert_ne!(v, u32::MAX, "unreachable arc");
                        v as f64 / scale
                    })
                    .collect()
            })
            .collect()
    };
    let minutes = matrix(60000.);
    let distance = matrix(300000.);
    assert!(bytes.next().is_none() && remainder.is_empty());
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
        minutes,
        distance,
    };
    let answer = solve(
        &state,
        seed,
        Duration::from_millis(100).saturating_sub(start.elapsed()),
        &mode,
    );
    println!("{}", start.elapsed().as_nanos());
    for (mark, ids) in [("A", answer.accepted), ("R", answer.rejected)] {
        print!("{mark}");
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
