use tourmill_sdk::{decide, Error, Lock, Request, Snapshot, Stop, Truck};

fn parcel(id: u32, x: f64, release: f64) -> Request {
    Request {
        release,
        stop: Stop {
            id,
            xy: (x, 0.),
            demand: 1,
            ready: release,
            due: 55.,
            service: 2.,
        },
    }
}
fn main() -> Result<(), Error> {
    let mut state = Snapshot {
        now: 5.,
        depot: (0., 0.),
        close: 70.,
        reload: 6.,
        capacity: 2,
        jobs: vec![parcel(41, 8., 5.)],
        pending: vec![],
        new: vec![41],
        canceled: vec![],
        trucks: vec![Truck {
            node: 0,
            ready: 5.,
            lock: Lock::None,
            onboard: vec![],
            trips: vec![vec![]],
        }],
    };
    let first = decide(&state, 7, 100)?;
    println!("{first:?}");
    if first.accepted.is_empty() {
        return Ok(());
    }
    // The caller dispatched at 5. At 8 the customer cancels during the
    // 8-minute drive. Keep that parcel on board and finish the locked leg.
    state.now = 8.;
    state.trucks[0] = Truck {
        node: 41,
        ready: 13.,
        lock: Lock::Travel,
        onboard: first.plan[0][1].clone(),
        trips: vec![vec![]],
    };
    state.canceled = vec![41];
    state.jobs.push(parcel(93, 3., 8.));
    state.new = vec![93];
    // Return at 21, reload until 27, then a possible new depot trip.
    println!("{:?}", decide(&state, 8, 100)?);
    Ok(())
}
