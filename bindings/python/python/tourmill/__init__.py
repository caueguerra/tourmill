"""Tourmill local RC. Inputs are copied before native work; results are yours.

Times are minutes except for budget_ms and elapsed_ms. Use plain lists and
(x, y) tuples. ID zero denotes the depot. No mutable fleet state is retained.
"""
from dataclasses import dataclass
from typing import Literal

from . import _native
from ._native import (InvalidInput as InvalidInput, NoIncumbent as NoIncumbent,
                      SearchTimeout as SearchTimeout, VerificationError as VerificationError,
                      SolverError as SolverError)


@dataclass
class Customer:
    """Capacity-only delivery at integer coordinates."""
    id: int
    xy: tuple[int, int]
    demand: int


@dataclass
class Capacity:
    """Homogeneous vehicles with no fleet cost or limit."""
    depot: tuple[int, int]
    capacity: int
    customers: list[Customer]


@dataclass
class Stop:
    """Inclusive ready/due limits on service start, not departure."""
    id: int
    xy: tuple[float, float]
    demand: int
    ready: float
    due: float
    service: float


@dataclass
class Timed:
    """Unit speed, depot opening/return times and maximum fleet."""
    depot: tuple[float, float]
    open: float
    close: float
    capacity: int
    fleet: int
    stops: list[Stop]


@dataclass
class Request:
    """Revealed job and its release minute."""
    stop: Stop
    release: float


@dataclass
class Truck:
    """Projected endpoint and finish, physical inventory, then remaining manifests."""
    node: int
    ready: float
    lock: Literal['none', 'travel', 'service']
    onboard: list[int]
    trips: list[list[int]]


@dataclass
class Snapshot:
    """Post-cancellation batch. Pending excludes service already started."""
    now: float
    depot: tuple[float, float]
    close: float
    reload: float
    capacity: int
    jobs: list[Request]
    trucks: list[Truck]
    pending: list[int]
    new: list[int]
    canceled: list[int]


@dataclass
class Visit:
    """Minutes; slack is local due minus start."""
    arrival: float
    start: float
    wait: float
    departure: float
    slack: float


@dataclass
class Route:
    """IDs include both depot endpoints. Timed visits align with IDs."""
    ids: list[int]
    load: int
    distance: float
    schedule: list[Visit] | None


@dataclass
class Solution:
    """Verified static result. Elapsed measures the Rust SDK call only."""
    routes: list[Route]
    distance: float
    fleet: int
    elapsed_ms: float


@dataclass
class Decision:
    """One replacement plan in truck order. Distance excludes locked travel."""
    accepted: list[int]
    rejected: list[int]
    plan: list[list[list[int]]]
    loads: list[int]
    distance: float
    fleet: int
    elapsed_ms: float


def solve(problem: Capacity, *, seed: int = 1, budget_ms: int | None = None,
          moves: int | None = None) -> Solution:
    """Minimize rounded-edge distance. Default 100 ms; moves replaces wall time."""
    if moves is not None and budget_ms is not None:
        raise InvalidInput('choose moves or budget_ms, not both')
    return _native.solve(problem, seed, 100 if budget_ms is None else budget_ms, moves)


def solve_timed(problem: Timed, *, seed: int = 1, budget_ms: int = 100) -> Solution:
    """Seek fewer vehicles, then shorter unrounded distance. Nominal budget only."""
    return _native.solve_timed(problem, seed, budget_ms)


def decide(snapshot: Snapshot, *, seed: int = 1, budget_ms: int = 100) -> Decision:
    """Apply the dispatch policy once. No execution or state changes."""
    return _native.decide(snapshot, seed, budget_ms)
