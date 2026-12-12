//! Compile the pinned Wave 5 implementation with a narrow road-cost overlay.
//! Never edit the original module or maintain a second copy of its policy.
use std::{env, fs, path::PathBuf};
fn main() {
    println!("cargo:rerun-if-changed=../dynamic.rs");
    println!("cargo:rustc-check-cfg=cfg(road_compiled)");
    println!("cargo:rustc-cfg=road_compiled");
    let mut code = fs::read_to_string("../dynamic.rs").unwrap();
    code = code.replacen("//!", "//", 1);
    let begin = code.find("        let d = state").unwrap();
    let end = code.find("        Self { state, d, end }").unwrap();
    code.replace_range(begin..end, "        let d = state.minutes.clone();\n");
    for (old,new) in [
        ("pub struct Snapshot {","pub struct Snapshot {\n    pub minutes:Vec<Vec<f64>>, pub distance:Vec<Vec<f64>>,"),
        ("cost += edge;","cost += self.state.distance[last][v];"),
        ("cost += self.d[last][0];","cost += self.state.distance[last][0];"),
        ("pub fn solve(state: &Snapshot, seed: u64, budget: Duration, control: bool)","pub fn solve(state: &Snapshot, seed: u64, budget: Duration, mode: &str)"),
        ("let (plan, accepted) = if control {\n        replan(&m, seed)\n    } else {\n        policy(&m, seed)\n    };", "let (plan, accepted) = match mode {\n        \"insertion\" => {let mut p=state.plan.clone();let a=admit(&m,&mut p,&state.new);(p,a)},\n        \"wave5\"=>policy(&m,seed),\n        \"policy\"=>candidate::choose(&m,seed),\n        _=>panic!(\"bad mode\"),\n    };"),
    ] { assert_eq!(code.matches(old).count(),1,"Wave 5 seam drift: {old}");code=code.replace(old,new); }
    fs::write(
        PathBuf::from(env::var_os("OUT_DIR").unwrap()).join("control.rs"),
        code,
    )
    .unwrap();
}
