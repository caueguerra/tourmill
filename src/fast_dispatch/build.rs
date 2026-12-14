//! Derive this binary from the frozen policies. Fail the build rather than
//! silently applying an optimization at the wrong call site after source drift.
use std::{env, fs, path::Path, process::Command};

fn read(path: &str) -> String {
    println!("cargo:rerun-if-changed={path}");
    fs::read_to_string(path).unwrap()
}

fn unique(code: &str, seam: &str) -> usize {
    assert_eq!(code.matches(seam).count(), 1, "dispatch seam drift: {seam}");
    code.find(seam).unwrap()
}

fn replace(code: &mut String, old: &str, new: &str) {
    let start = unique(code, old);
    code.replace_range(start..start + old.len(), new);
}

fn control(out: &Path) -> String {
    // The road overlay is a standalone build script with a private main. Run
    // it on the host with the same relative paths and OUT_DIR as its own crate.
    println!("cargo:rerun-if-changed=../road/build.rs");
    let script = out.join(format!("road-build{}", env::consts::EXE_SUFFIX));
    assert!(Command::new(env::var_os("RUSTC").unwrap())
        .args(["--edition=2021", "../road/build.rs", "-o"])
        .arg(&script)
        .status()
        .unwrap()
        .success());
    assert!(Command::new(script).status().unwrap().success());
    let mut code = fs::read_to_string(out.join("control.rs")).unwrap();
    // Tests compile the original control alongside the optimized implementation.
    fs::write(out.join("reference.rs"), &code).unwrap();
    replace(
        &mut code,
        "    end: Instant,",
        "    end: Instant,\n    cache: SlotCache,\n    labels: labels::Cache,",
    );
    replace(
        &mut code,
        "Self { state, d, end }",
        "Self { state, d, end, cache: SlotCache::new(), labels: labels::Cache::new(state.trucks.len()) }",
    );
    // Share the label evaluator between full enumeration and best-only scans.
    // Keep the original stable sort and all callers' placement order intact.
    let start = unique(&code, "        for (i, trips) in plan.iter_mut().enumerate() {\n            let (base, _) = self.route(i, trips).unwrap();");
    let end = unique(&code, "        result.sort_by(|a, b| {");
    code.replace_range(start..end, "        for (i, trips) in plan.iter().enumerate() {\n            self.visit_slots(i, trips, v, |slot, _| result.push(slot));\n        }\n");
    replace(
        &mut code,
        "if let Some(slot) = m.slots(plan, v).first()",
        "if let Some((slot, _)) = m.first_two(plan, v, Rank::Distance).0",
    );
    replace(
        &mut code,
        "let options = m.slots(&mut plan, v);
            if let Some(&slot) = options.first() {
                let second = options
                    .iter()
                    .find(|x| x.i != slot.i)
                    .map_or(1000., |x| x.extra);",
        "let (first, other) = m.first_two(&mut plan, v, Rank::Distance);
            if let Some((slot, _)) = first {
                let second = other.map_or(1000., |x| x.0.extra);",
    );
    replace(
        &mut code,
        "if let Some(pos) = m.slots(&mut trial, w).first()",
        "if let Some((pos, _)) = m.first_two(&mut trial, w, Rank::Distance).0",
    );
    // Keep the reference beam for a differential test; only change how
    // children are materialized, not the order, skip rule or width.
    let begin = unique(&code, "        let mut children = vec![];");
    let end = unique(&code, "    }\n    for (alt, a) in beam {");
    let expansion = &code[begin..end];
    assert!(expansion.contains(".take(20)"), "beam width drift");
    let original = format!("fn reference_beam(m: &Model, mut beam: Vec<(Plan, Trip)>, v: usize, order: &[usize], step: usize, accepted: &[usize]) -> Vec<(Plan, Trip)> {{ let plan = &m.state.plan; {expansion} beam }}");
    fs::write(out.join("reference_beam.rs"), original).unwrap();
    code.replace_range(
        begin..end,
        "        beam = beam::expand(m, beam, v, order.len() - step, accepted.len());\n",
    );
    code.push_str("\ninclude!(concat!(env!(\"CARGO_MANIFEST_DIR\"), \"/slots.rs\"));\n");
    code
}

fn candidate() -> String {
    let mut code = read("../road/candidate.rs");
    replace(
        &mut code,
        "fn placement(",
        "#[cfg(test)]\npub(super) fn placement(",
    );
    // Cached queries no longer need a parallel vector of base routes.
    for (plan, trips) in [("trial", "t"), ("t", "trips")] {
        replace(
            &mut code,
            &format!(
                "        let mut base: Vec<_> = {plan}
            .iter()
            .enumerate()
            .map(|(i, {trips})| m.route(i, {trips}).unwrap())
            .collect();\n"
            ),
            "",
        );
        replace(
            &mut code,
            &format!("base[slot.i] = m.route(slot.i, &{plan}[slot.i]).unwrap();"),
            "",
        );
    }
    replace(
        &mut code,
        "if let Some(&(slot, _)) = placement(m, &mut trial, v, &base, 2.).first()",
        "if let Some((slot, _)) = m.first_two(&mut trial, v, Rank::Road(2)).0",
    );
    replace(
        &mut code,
        "let choices = placement(m, &mut t, v, &base, (round % 4) as f64);
                if let Some(&(slot, c)) = choices.first() {
                    let penalty = choices
                        .iter()
                        .find(|(x, _)| x.i != slot.i)
                        .map_or(100., |p| p.1)
                        - c;",
        "let (first, other) = m.first_two(&mut t, v, Rank::Road((round % 4) as u8));
                if let Some((slot, c)) = first {
                    let penalty = other.map_or(100., |p| p.1) - c;",
    );
    replace(
        &mut code,
        "if let Some(slot) = m.slots(&mut tmp, v).first()",
        "if let Some((slot, _)) = m.first_two(&mut tmp, v, Rank::Distance).0",
    );
    code
}

fn main() {
    let out = std::path::PathBuf::from(env::var_os("OUT_DIR").unwrap());
    fs::write(out.join("control.rs"), control(&out)).unwrap();
    fs::write(out.join("candidate.rs"), candidate()).unwrap();

    let mut economic = read("../economics/search.rs");
    replace(
        &mut economic,
        "let a = rescue(m, q, improve(m, q, road(m, q, seed)));",
        "from_road(m, q, road(m, q, seed))
}

pub(super) fn from_road(m: &Model, q: &Market, start: Answer) -> Answer {
    let a = rescue(m, q, improve(m, q, start));",
    );
    fs::write(out.join("economic.rs"), economic).unwrap();

    // Reuse just the raw seeded plan. The two branches must still apply
    // different overflow rules (service's book vs controls' fallback).
    let mut search = read("../service/search.rs");
    replace(
        &mut search,
        "let (plan, internal) = candidate::choose(m, seed);",
        "let (plan, internal) = candidate::choose(m, seed);
    let start = fallback(m, q, plan.clone(), internal.clone());",
    );
    replace(
        &mut search,
        "let other = economic::choose(m, q, seed);",
        "let other = economic::from_road(m, q, start);",
    );
    fs::write(out.join("search.rs"), search).unwrap();

    let service = read("../service/main.rs");
    let begin = unique(&service, "struct Input<'a>");
    let end = unique(&service, "fn main() {");
    fs::write(out.join("parse.rs"), &service[begin..end]).unwrap();
}
