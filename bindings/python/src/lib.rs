//! Copy bounded Python records under the GIL; detach only owned Rust data.
use pyo3::{
    conversion::FromPyObjectOwned,
    create_exception,
    exceptions::PyException,
    prelude::*,
    types::{PyBool, PyList, PyString, PyTuple},
};
use tourmill_sdk as sdk;

create_exception!(tourmill, SolverError, PyException);
create_exception!(tourmill, InvalidInput, SolverError);
create_exception!(tourmill, SearchTimeout, SolverError);
create_exception!(tourmill, NoIncumbent, SolverError);
create_exception!(tourmill, VerificationError, SolverError);

fn error(e: sdk::Error) -> PyErr {
    let text = e.to_string();
    match e {
        sdk::Error::Invalid(_) => InvalidInput::new_err(text),
        sdk::Error::Timeout => SearchTimeout::new_err(text),
        sdk::Error::NoIncumbent => NoIncumbent::new_err(text),
        sdk::Error::Verification(_) => VerificationError::new_err(text),
        sdk::Error::Internal => SolverError::new_err(text),
    }
}
type Obj<'py> = Bound<'py, PyAny>;
fn input<T>(read: impl FnOnce() -> PyResult<T>) -> PyResult<T> {
    read().map_err(|e| InvalidInput::new_err(e.to_string()))
}
fn number<'py, T: FromPyObjectOwned<'py>>(v: &Obj<'py>) -> PyResult<T> {
    if v.is_instance_of::<PyBool>() {
        return Err(InvalidInput::new_err("expected a number, not bool"));
    }
    v.extract().map_err(Into::into)
}
fn field<'py, T: FromPyObjectOwned<'py>>(v: &Obj<'py>, name: &str) -> PyResult<T> {
    number(&v.getattr(name)?)
}
fn pair<'py, T: FromPyObjectOwned<'py>>(v: &Obj<'py>, name: &str) -> PyResult<(T, T)> {
    let xy = v.getattr(name)?;
    let xy = xy.cast_exact::<PyTuple>()?;
    if xy.len() != 2 {
        return Err(InvalidInput::new_err("expected two coordinates"));
    }
    Ok((number(&xy.get_item(0)?)?, number(&xy.get_item(1)?)?))
}
// Check exact container lengths before copying, including aggregate nested plans.
fn list<'py, T>(
    v: &Obj<'py>,
    limit: usize,
    mut read: impl FnMut(&Obj<'py>) -> PyResult<T>,
) -> PyResult<Vec<T>> {
    let items = v.cast_exact::<PyList>()?;
    let n = items.len();
    if n > limit {
        return Err(InvalidInput::new_err("too many entries"));
    }
    (0..n).map(|i| read(&items.get_item(i)?)).collect()
}
fn stop(v: &Obj<'_>) -> PyResult<sdk::Stop> {
    Ok(sdk::Stop {
        id: field(v, "id")?,
        xy: pair(v, "xy")?,
        demand: field(v, "demand")?,
        ready: field(v, "ready")?,
        due: field(v, "due")?,
        service: field(v, "service")?,
    })
}
fn snapshot(v: &Obj<'_>) -> PyResult<sdk::Snapshot> {
    let jobs = list(&v.getattr("jobs")?, sdk::MAX_JOBS, |j| {
        Ok(sdk::Request {
            stop: stop(&j.getattr("stop")?)?,
            release: field(j, "release")?,
        })
    })?;
    let n = jobs.len();
    let mut remaining = n;
    let mut inventory = n;
    let trucks = list(&v.getattr("trucks")?, sdk::MAX_TRUCKS, |t| {
        let onboard = list(&t.getattr("onboard")?, inventory, number)?;
        inventory -= onboard.len();
        let trips = list(&t.getattr("trips")?, remaining + 1, |r| {
            let ids = list(r, remaining, number)?;
            remaining -= ids.len();
            Ok(ids)
        })?;
        let lock = match t.getattr("lock")?.cast_exact::<PyString>()?.to_str()? {
            "none" => sdk::Lock::None,
            "travel" => sdk::Lock::Travel,
            "service" => sdk::Lock::Service,
            _ => return Err(InvalidInput::new_err("unknown lock")),
        };
        Ok(sdk::Truck {
            node: field(t, "node")?,
            ready: field(t, "ready")?,
            lock,
            onboard,
            trips,
        })
    })?;
    Ok(sdk::Snapshot {
        now: field(v, "now")?,
        depot: pair(v, "depot")?,
        close: field(v, "close")?,
        reload: field(v, "reload")?,
        capacity: field(v, "capacity")?,
        jobs,
        trucks,
        pending: list(&v.getattr("pending")?, n, number)?,
        new: list(&v.getattr("new")?, n, number)?,
        canceled: list(&v.getattr("canceled")?, n, number)?,
    })
}
fn solution(py: Python<'_>, s: sdk::Solution) -> PyResult<Obj<'_>> {
    let module = py.import("tourmill")?;
    let visit = module.getattr("Visit")?;
    let route = module.getattr("Route")?;
    let mut routes = vec![];
    for r in s.routes {
        let schedule = r
            .schedule
            .map(|visits| {
                visits
                    .into_iter()
                    .map(|v| visit.call1((v.arrival, v.start, v.wait, v.departure, v.slack)))
                    .collect::<PyResult<Vec<_>>>()
            })
            .transpose()?;
        routes.push(route.call1((r.ids, r.load, r.distance, schedule))?);
    }
    module.getattr("Solution")?.call1((
        routes,
        s.distance,
        s.fleet,
        s.elapsed.as_secs_f64() * 1000.,
    ))
}
#[pyfunction]
fn solve<'py>(
    py: Python<'py>,
    problem: &Obj<'py>,
    seed: &Obj<'py>,
    budget_ms: &Obj<'py>,
    moves: Option<&Obj<'py>>,
) -> PyResult<Obj<'py>> {
    let (p, seed, budget) = input(|| {
        let customers = list(&problem.getattr("customers")?, sdk::MAX_CUSTOMERS, |v| {
            Ok(sdk::Customer {
                id: field(v, "id")?,
                xy: pair(v, "xy")?,
                demand: field(v, "demand")?,
            })
        })?;
        let budget = match moves {
            Some(n) => sdk::Budget::Moves(number(n)?),
            None => sdk::Budget::WallMs(number(budget_ms)?),
        };
        Ok((
            sdk::Capacity {
                depot: pair(problem, "depot")?,
                capacity: field(problem, "capacity")?,
                customers,
            },
            number(seed)?,
            budget,
        ))
    })?;
    solution(
        py,
        py.detach(move || sdk::solve(&p, seed, budget))
            .map_err(error)?,
    )
}
#[pyfunction]
fn solve_timed<'py>(
    py: Python<'py>,
    problem: &Obj<'py>,
    seed: &Obj<'py>,
    budget_ms: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let (p, seed, ms) = input(|| {
        Ok((
            sdk::Timed {
                depot: pair(problem, "depot")?,
                open: field(problem, "open")?,
                close: field(problem, "close")?,
                capacity: field(problem, "capacity")?,
                fleet: field(problem, "fleet")?,
                stops: list(&problem.getattr("stops")?, sdk::MAX_TIMED, stop)?,
            },
            number(seed)?,
            number(budget_ms)?,
        ))
    })?;
    solution(
        py,
        py.detach(move || sdk::solve_timed(&p, seed, ms))
            .map_err(error)?,
    )
}
#[pyfunction]
fn decide<'py>(
    py: Python<'py>,
    problem: &Obj<'py>,
    seed: &Obj<'py>,
    budget_ms: &Obj<'py>,
) -> PyResult<Obj<'py>> {
    let (s, seed, ms) = input(|| Ok((snapshot(problem)?, number(seed)?, number(budget_ms)?)))?;
    let d = py
        .detach(move || sdk::decide(&s, seed, ms))
        .map_err(error)?;
    py.import("tourmill")?.getattr("Decision")?.call1((
        d.accepted,
        d.rejected,
        d.plan,
        d.loads,
        d.distance,
        d.fleet,
        d.elapsed.as_secs_f64() * 1000.,
    ))
}
#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add("SolverError", m.py().get_type::<SolverError>())?;
    m.add("InvalidInput", m.py().get_type::<InvalidInput>())?;
    m.add("SearchTimeout", m.py().get_type::<SearchTimeout>())?;
    m.add("NoIncumbent", m.py().get_type::<NoIncumbent>())?;
    m.add("VerificationError", m.py().get_type::<VerificationError>())?;
    m.add_function(wrap_pyfunction!(solve, m)?)?;
    m.add_function(wrap_pyfunction!(solve_timed, m)?)?;
    m.add_function(wrap_pyfunction!(decide, m)?)?;
    Ok(())
}
