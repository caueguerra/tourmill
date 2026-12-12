from tourmill import Capacity, Customer, solve

problem = Capacity((0, 0), 3, [Customer(91, (1, 1), 2), Customer(24, (3, 4), 1)])
result = solve(problem, seed=7, moves=5000)
print(result.routes, result.elapsed_ms)
