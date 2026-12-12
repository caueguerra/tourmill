use tourmill_sdk::{solve_timed, Error, Stop, Timed};

fn main() -> Result<(), Error> {
    let p = Timed {
        depot: (0., 0.),
        open: 0.,
        close: 20.,
        capacity: 3,
        fleet: 1,
        stops: vec![Stop {
            id: 91,
            xy: (1., 1.),
            demand: 2,
            ready: 5.,
            due: 5.,
            service: 3.,
        }],
    };
    let result = solve_timed(&p, 7, 100)?;
    println!("{:#?}", result.routes);
    Ok(())
}
