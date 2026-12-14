//! Opt-in dispatch adapter. One snapshot per call, even in worker mode.
//! Only the wire buffers live across requests; never the model or search cache.
use std::io::{self, BufRead, Read, Write};

include!(concat!(env!("OUT_DIR"), "/control.rs"));
mod beam;
mod candidate {
    include!(concat!(env!("OUT_DIR"), "/candidate.rs"));
}
#[path = "../economics/controls.rs"]
mod controls;
mod economic {
    include!(concat!(env!("OUT_DIR"), "/economic.rs"));
}
#[path = "../service/hybrid.rs"]
mod hybrid;
mod labels;
mod search {
    include!(concat!(env!("OUT_DIR"), "/search.rs"));
}
#[cfg(test)]
mod tests;
use controls::*;
include!(concat!(env!("OUT_DIR"), "/parse.rs"));

const MAX_REQUEST: usize = 16 << 20;
const MAX_RESPONSE: usize = 1 << 20;

fn dispatch(mode: &str, buf: &[u8], response: &mut Vec<u8>) -> io::Result<()> {
    let start = Instant::now();
    let (state, market, seed, recent) = parse(buf);
    let m = Model::new(&state, start + Duration::from_millis(90));
    let initialized = start.elapsed().as_nanos();
    let answer = match mode {
        "road" => road(&m, &market, seed),
        "myopic" => myopic(&m, &market),
        "economic" => economic::choose(&m, &market, seed),
        "hybrid75" => hybrid::choose(&m, &market, 75),
        "hybrid100" => hybrid::choose(&m, &market, 100),
        "hybrid125" => hybrid::choose(&m, &market, 125),
        "outsource" => fallback(&m, &market, state.plan.clone(), vec![]),
        "candidate" | "profile" => search::choose(&m, &market, seed, &recent),
        _ => return Err(io::Error::new(io::ErrorKind::InvalidInput, "unknown mode")),
    };
    let answer = if m.done() {
        fallback(&m, &market, state.plan.clone(), vec![])
    } else {
        answer
    };
    let elapsed = start.elapsed().as_nanos();
    if elapsed >= 100_000_000 {
        return Err(io::Error::new(io::ErrorKind::TimedOut, "late decision"));
    }
    if mode == "profile" {
        writeln!(response, "{elapsed} {initialized}")?;
    } else {
        writeln!(response, "{elapsed}")?;
    }
    for (marker, ids) in [
        ("I", answer.internal),
        ("E", answer.external),
        ("D", answer.declined),
    ] {
        write!(response, "{marker}")?;
        for v in ids {
            write!(response, " {v}")?;
        }
        writeln!(response)?;
    }
    for (i, trips) in answer.plan.into_iter().enumerate() {
        write!(response, "{i} {}", trips.len())?;
        for trip in trips {
            write!(response, " {}", trip.len())?;
            for v in trip {
                write!(response, " {v}")?;
            }
        }
        writeln!(response)?;
    }
    writeln!(response, "END")
}

fn read_frame(input: &mut impl BufRead, buf: &mut Vec<u8>) -> io::Result<bool> {
    if input.fill_buf()?.is_empty() {
        return Ok(false);
    }
    let mut header = [0; 4];
    input.read_exact(&mut header)?;
    let len = u32::from_le_bytes(header) as usize;
    if !(1..=MAX_REQUEST).contains(&len) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid request length",
        ));
    }
    buf.resize(len, 0);
    input.read_exact(buf)?;
    Ok(true)
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let mode = args.next().unwrap_or_else(|| "candidate".into());
    let worker = match args.next().as_deref() {
        None => false,
        Some("--worker") if args.next().is_none() => true,
        _ => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected MODE [--worker]",
            ))
        }
    };
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut buf = Vec::new();
    let mut response = Vec::new();
    if !worker {
        input
            .by_ref()
            .take(MAX_REQUEST as u64 + 1)
            .read_to_end(&mut buf)?;
        if buf.len() > MAX_REQUEST {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "oversized request",
            ));
        }
    }
    output.write_all(b"READY\n")?;
    output.flush()?;
    loop {
        if worker && !read_frame(&mut input, &mut buf)? {
            break;
        }
        response.clear();
        dispatch(&mode, &buf, &mut response)?;
        if response.len() > MAX_RESPONSE {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "oversized response",
            ));
        }
        if worker {
            output.write_all(&(response.len() as u32).to_le_bytes())?;
        }
        output.write_all(&response)?;
        output.flush()?;
        if !worker {
            break;
        }
    }
    Ok(())
}

#[cfg(test)]
mod framing {
    use super::*;
    #[test]
    fn eof_only_between_frames() {
        let mut buf = vec![];
        let mut data = &b"\x02\0\0\0ab\x01\0\0\0c"[..];
        assert!(read_frame(&mut data, &mut buf).unwrap());
        assert_eq!(buf, b"ab");
        assert!(read_frame(&mut data, &mut buf).unwrap());
        assert_eq!(buf, b"c");
        assert!(!read_frame(&mut data, &mut buf).unwrap());
        for mut invalid in [
            &b"\0\0\0\0"[..],
            b"\x01\0",
            b"\x02\0\0\0a",
            b"\xff\xff\xff\xff",
        ] {
            assert!(read_frame(&mut invalid, &mut buf).is_err());
        }
    }
}
