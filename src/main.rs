//! Parsed data only: no instance metadata enters the solver.
use std::io::{self, Read, Write};
use std::time::{Duration, Instant};
use tourmill::{Budget, Problem};

mod tw_cli;

fn main() {
    if std::env::args().nth(1).as_deref() == Some("vrptw") {
        return tw_cli::run();
    }
    let mut args = std::env::args().skip(1);
    let seed = args.next().unwrap().parse().unwrap();
    let mode = args.next().unwrap();
    let value = args.next().unwrap().parse().unwrap();
    let budget = match mode.as_str() {
        "--ms" => Budget::Wall(Duration::from_millis(value)),
        "--moves" => Budget::Moves(value),
        _ => panic!("usage: tourmill SEED --ms N | --moves N < sanitized-input"),
    };
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).unwrap();
    let mut tokens = input.split_whitespace().map(|x| x.parse::<i32>().unwrap());
    let capacity = tokens.next().unwrap();
    let mut xy = vec![];
    let mut demand = vec![];
    while let Some(x) = tokens.next() {
        xy.push((x, tokens.next().unwrap()));
        demand.push(tokens.next().unwrap());
    }
    let problem = Problem {
        capacity,
        xy,
        demand,
    };
    println!("READY");
    io::stdout().flush().unwrap();
    let start = Instant::now();
    let report = tourmill::observed(&problem, seed, budget);
    let elapsed = start.elapsed().as_nanos();
    println!(
        "{elapsed} {} {} {} {}",
        report.moves,
        report.first.as_nanos(),
        report.best.as_nanos(),
        report.cost
    );
    for route in report.routes {
        print!("0");
        for i in route {
            print!(" {i}");
        }
        println!(" 0");
    }
    println!("INITIAL");
    for route in report.initial {
        print!("0");
        for i in route {
            print!(" {i}");
        }
        println!(" 0");
    }
    println!("END");
}
