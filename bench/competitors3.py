"""Single-thread adapters: library import outside timer; all problem-dependent work inside."""
import sys, math
from importlib.metadata import version
from time import perf_counter_ns as now
import numpy as np

name, seed, budget = sys.argv[1:]
seed=int(seed); budget=int(budget)
if name=='hgs':
    import hygese as h
    assert version('hygese')=='0.1.0'
else:
    import pyvrp as v
    assert version('pyvrp')==('0.11.3' if name.startswith('old') else '0.14.1')
cap=int(sys.stdin.readline());points=[tuple(map(int,line.split())) for line in sys.stdin]
print('READY',flush=True)
start=now();n=len(points)-1
xy=np.array([(x,y) for x,y,_ in points],dtype=np.int64);q=[a[2] for a in points]
# The short-budget diagnostic showed PyVRP may finish a long iteration
# after the stop callback. Reserve more than one observed 8 ms overrun.
reserve=max(6 if name=='hgs' else 12,0.05*budget)
end=start+int((budget-reserve)*1e6)
if name=='hgs':
    data=dict(x_coordinates=xy[:,0],y_coordinates=xy[:,1],demands=q,vehicle_capacity=cap,num_vehicles=n)
    params=h.AlgorithmParameters(seed=seed,timeLimit=max(0.0001,(end-now())/1e9))
    result=h.Solver(parameters=params,verbose=False).solve_cvrp(data,rounding=True)
    routes=result.routes;claimed=int(result.cost)
else:
    dx=xy[:,0,None]-xy[:,0];dy=xy[:,1,None]-xy[:,1]
    dist=np.floor(np.sqrt(dx*dx+dy*dy)+0.5).astype(np.int64)
    if name.startswith('old'):
        clients=[v.Client(x,y,delivery=[a]) for x,y,a in points[1:]]
        trucks=n if name=='old' else min(n,math.ceil(1.4*sum(q)/cap)+4)
        data=v.ProblemData(clients,[v.Depot(*points[0][:2])],[v.VehicleType(num_available=trucks,capacity=[cap])],[dist],[dist])
        result=v.solve(data,lambda *_:now()>=end,seed=seed,collect_stats=False)
        routes=[list(r.visits()) for r in result.best.routes()]
    else:
        locs=[v.Location(x,y) for x,y,_ in points]
        clients=[v.Client(i,delivery=[q[i]]) for i in range(1,n+1)]
        data=v.ProblemData(locs,clients,[v.Depot(0)],[v.VehicleType(num_available=n,capacity=[cap])],[dist],[dist])
        # A timed feasible sweep avoids a one-customer-per-vehicle starting point
        # without imposing an artificial limit on the free fleet.
        x,y,_=points[0];routes=[];load=cap
        for i in sorted(range(1,n+1),key=lambda j:math.atan2(points[j][1]-y,points[j][0]-x)):
            if load+q[i]>cap: routes.append([]);load=0
            routes[-1].append(i-1);load+=q[i]
        init=v.Solution(data,routes)
        result=v.solve(data,lambda *_:now()>=end,seed=seed,collect_stats=False,initial_solution=init)
        routes=[[a.idx+1 for a in r if a.is_client()] for r in result.best.routes()]
    claimed=int(result.best.distance())
ns=now()-start
print(ns,0,claimed)
for r in routes: print(0,*r,0)
print('END')
