use super::*;

// Value only differences between possible suffixes. Previously earned margins
// and invoices are sunk. No credit for the cost of an unused quote.
fn value(m:&Model,q:&Market,x:&Answer)->f64 {
    let revenue:i64=x.internal.iter().chain(&x.external).map(|&v|q.offers[v].margin).sum();
    let fees:i64=x.external.iter().map(|&v|q.offers[v].fee).sum();
    let penalties:i64=x.declined.iter().map(|&v|q.offers[v].penalty).sum();
    let trucks=x.plan.iter().enumerate().map(|(i,t)|{let (d,end)=m.route(i,t).unwrap();q.truck(d,end)}).sum::<f64>();
    (revenue-fees-penalties-q.churn*changes(m,&x.plan) as i64) as f64-trucks
}

pub(super) fn choose(m:&Model,q:&Market,seed:u64)->Answer {
    let mut best=road(m,q,seed);
    let other=myopic(m,q);
    if value(m,q,&other)>value(m,q,&best)+EPS {best=other;}
    best
}
