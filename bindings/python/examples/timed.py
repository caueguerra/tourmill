from tourmill import Timed, Stop, solve_timed

problem = Timed((0, 0), 0, 20, 3, 1, [Stop(91, (1, 1), 2, 5, 5, 3)])
result = solve_timed(problem, seed=7, budget_ms=100)
for route in result.routes:
    print(route.distance, route.load)
    for customer, visit in zip(route.ids, route.schedule or []):
        print(customer, visit)
