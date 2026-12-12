"""PyVRP 0.14.1: fleet-first integer approximation, never a SINTEF reference."""
from importlib.metadata import version
from time import perf_counter_ns as now
import sys
import numpy as np
import pyvrp as p

if version('pyvrp')!='0.14.1': raise ValueError('wrong PyVRP version')
seed=int(sys.argv[1]);fleet,cap,n=map(int,sys.stdin.readline().split())
rows=[list(map(int,sys.stdin.readline().split())) for _ in range(n)]
print('READY',flush=True)
start=now();scale=1_000_000
xy=np.array([a[:2] for a in rows],dtype=np.int64)
dx=xy[:,0,None]-xy[:,0];dy=xy[:,1,None]-xy[:,1]
dist=np.rint(np.sqrt(dx*dx+dy*dy)*scale).astype(np.int64)
locations=[p.Location(x,y) for x,y,*_ in rows]
clients=[p.Client(i,delivery=[q],tw_early=a*scale,tw_late=b*scale,service_duration=t*scale)
         for i,(_,_,q,a,b,t) in enumerate(rows) if i]
a,b=rows[0][3:5];dep=p.Depot(0,tw_early=a*scale,tw_late=b*scale)
# A feasible schedule cannot travel more than the sum of all shift lengths.
fixed=fleet*(b-a)*scale+1
truck=p.VehicleType(num_available=fleet,capacity=[cap],tw_early=a*scale,tw_late=b*scale,fixed_cost=fixed)
data=p.ProblemData(locations,clients,[dep],[truck],[dist],[dist])
res=p.solve(data,lambda *_:now()-start>=950_000_000,seed=seed,collect_stats=False)
routes=[[a.idx+1 for a in r if a.is_client()] for r in res.best.routes()]
ns=now()-start
if not res.best.is_feasible() or res.cost()!=fixed*len(routes)+res.best.distance():raise ValueError('peer objective/feasibility')
print(ns,0,0,int(res.best.distance()))
for r in routes:print(0,*r,0)
print('END')
