use tourmill_sdk::{solve, Budget, Capacity, Customer, Error};

fn main() -> Result<(), Error> {
    let problem = Capacity {
        depot: (0, 0),
        capacity: 3,
        customers: vec![
            Customer {
                id: 91,
                xy: (1, 1),
                demand: 2,
            },
            Customer {
                id: 24,
                xy: (3, 4),
                demand: 1,
            },
        ],
    };
    let result = solve(&problem, 7, Budget::Moves(5000))?;
    println!("{:?} in {:?}", result.routes, result.elapsed);
    Ok(())
}
