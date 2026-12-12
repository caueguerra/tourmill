"""Compare accelerated Rust insertion labels to the independent Python schedule."""
import random, subprocess as sp
from tw_measure import payload
from tw_verify import require, schedule, tests

tests()
rng=random.Random(40577)
exe='target/release/tourmill'
for case in range(32):
    nodes=[[0,0,0,2,rng.randrange(80,170),0]]
    for i in range(18):
        a=rng.randrange(0,100)
        nodes.append([rng.randrange(25),rng.randrange(25),rng.randrange(1,8),a,a+rng.randrange(5,70),rng.randrange(0,12)])
    cap=rng.randrange(10,45)
    def ok(route):
        try:schedule(nodes,[0,*route,0],cap)
        except ValueError:return False
        return True
    route=[]
    for v in rng.sample(range(1,19),rng.randrange(0,14)):
        i=rng.randrange(len(route)+1);candidate=route[:i]+[v]+route[i:]
        if ok(candidate):route=candidate
    result=sp.check_output([exe,'vrptw','probe'],input=payload((4,cap,nodes))+' '.join(map(str,route)).encode())
    actual=[tuple(map(int,line.split())) for line in result.splitlines()]
    expected=[(v,i,int(ok(route[:i]+[v]+route[i:]))) for v in range(1,19) if v not in route for i in range(len(route)+1)]
    require(actual==expected,f'probe case {case}')
# CVRP mode: fixed-move replay on an additive fixture only (no old holdout).
old=sp.check_output([exe,'42','--moves','0'],input=b'5\n0 0 0\n1 0 3\n2 0 4\n').decode().splitlines()
require(old[0]=='READY' and old[2:]==['0 1 0','0 2 0','INITIAL','0 1 0','0 2 0','END'],'CVRP CLI drift')
