use super::*;

// Prefer a dispatch that releases drivers earlier, while still charging the
// length of the selected directed path and preserving old links.
fn price(m: &Model, p: &Plan) -> f64 {
    let mut sum=0.;
    for (i,t) in p.iter().enumerate(){
        let (distance,end)=m.route(i,t).unwrap();
        sum+=distance+2.*(end-m.state.now);
    }
    sum+2.*changes(m,p) as f64
}

pub(super) fn choose(m: &Model, seed: u64) -> (Plan, Trip) {
    let (mut plan,mut jobs)=policy(m,seed);
    let (alt,a)=policy(m,seed.wrapping_mul(0x9e3779b97f4a7c15));
    if a.len()>jobs.len() || (a.len()==jobs.len() && price(m,&alt)+EPS<price(m,&plan)){plan=alt;jobs=a;}
    (plan,jobs)
}
