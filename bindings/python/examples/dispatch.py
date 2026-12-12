from tourmill import Request, Snapshot, Stop, Truck, decide


def parcel(order: int, x: float, release: float) -> Request:
    return Request(Stop(order, (x, 0), 1, release, 55, 2), release)


state = Snapshot(now=5, depot=(0, 0), close=70, reload=6, capacity=2,
                 jobs=[parcel(41, 8, 5)], pending=[], new=[41], canceled=[],
                 trucks=[Truck(0, 5, 'none', [], [[]])])
first = decide(state, seed=7)
print(first)
if first.accepted:
    # We dispatched at 5. Cancellation at 8 cannot undo the drive or unload cargo.
    state.now = 8
    state.trucks[0] = Truck(41, 13, 'travel', first.plan[0][1], [[]])
    state.canceled = [41]
    state.jobs.append(parcel(93, 3, 8))
    state.new = [93]
    # Return at 21 and reload until 27 before the next depot departure.
    print(decide(state, seed=8))
