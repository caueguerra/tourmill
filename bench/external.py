"""PyVRP adapter for the same sanitized input and caller/parent timing contract."""
from importlib.metadata import version
import sys
from time import perf_counter_ns
import numpy as np
import pyvrp

if version('pyvrp')!='0.11.3' or sys.argv[2:]!=['--ms','1000']:
    raise ValueError('wrong version or budget')
seed=int(sys.argv[1])
cap=int(sys.stdin.readline())
points=[tuple(map(int,line.split())) for line in sys.stdin]
print('READY',flush=True)
start=perf_counter_ns()
xy=np.array([(x,y) for x,y,_ in points],dtype=np.int64)
diff=xy[:,None,:]-xy[None,:,:]
dist=np.floor(np.sqrt((diff*diff).sum(axis=2))+0.5).astype(np.int64)
clients=[pyvrp.Client(x,y,delivery=[q]) for x,y,q in points[1:]]
depot=pyvrp.Depot(*points[0][:2])
fleet=pyvrp.VehicleType(num_available=len(clients),capacity=[cap])
data=pyvrp.ProblemData(clients,[depot],[fleet],[dist],[dist])
result=pyvrp.solve(data,lambda *_:perf_counter_ns()-start>=900_000_000,
                   seed=seed,collect_stats=False,display=False)
routes=[list(r.visits()) for r in result.best.routes()]
ns=perf_counter_ns()-start
print(ns,0)
for r in routes:
    print(0,*r,0)
print('END')
