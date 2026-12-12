"""Static OSM arcs, synthetic demand. No prior episode inputs."""
import json
import math
import random
from functools import lru_cache
from ledger import State, require, ROOT, sha, digest

DATA=ROOT/'bench/road/data'
WORK=ROOT/'target/road'
SOURCES=json.loads((DATA/'sources.json').read_text())

@lru_cache(None)
def table(area):
    path=DATA/(area+'.json');require(sha(path)==SOURCES[area]['table_sha256'],'road matrix drift')
    return json.loads(path.read_text())


def day(seed,area,variant):
    g=table(area);rng=random.Random(seed)
    vertices=rng.sample(range(1,len(g['xy'])),len(g['xy'])-1)
    active=5+variant%2;fleet=active+1+int(variant%3==2)
    close=290;reload=5;spec=dict(fleet=fleet,capacity=18,close=close,reload=reload,depot=0)
    def job(i,v,t,a,b,service,q):return dict(id=i,vertex=v,xy=g['xy'][v],release=t,open=a,due=b,service=service,demand=q)
    jobs=[job(0,0,0,0,close,0,0)];plan=[[[]] for _ in range(fleet)]
    x,y=g['xy'][0]
    initial=sorted([vertices.pop() for _ in range(active*8)],key=lambda v:math.atan2(g['xy'][v][1]-y,g['xy'][v][0]-x))
    for i in range(active):
        t=0.
        for k in range(1+int(i%3==0)):
            pool=initial[8*i:8*i+8] if k==0 else [vertices.pop() for _ in range(4)]
            trip=[];u=0
            while pool:
                v=min(pool,key=lambda v:g['ms'][u][v]);pool.remove(v)
                t+=g['ms'][u][v]/60000;u=v;service=rng.randint(2,5)
                trip.append(len(jobs));jobs.append(job(len(jobs),v,0,max(0,int(t)-rng.randint(0,14)),min(close,math.ceil(t)+rng.randint(6,25)),service,rng.randint(1,2)))
                t+=service
            plan[i].append(trip);t+=g['ms'][u][0]/60000+reload
    events=[];n=len(jobs);prior=list(range(1,n))
    for b in range(10):
        time=10+18*b+rng.randint(0,4)
        count=rng.randint(10,15) if b%3==0 else rng.randint(5,9)
        cancels=rng.sample(prior,min(len(prior),rng.randint(0,2)))
        prior=[v for v in prior if v not in cancels];arrivals=[]
        for _ in range(count):
            v=vertices.pop();early=time+rng.randint(0,24)
            due=min(close-3,early+rng.randint(16,42)+10*(variant%2))
            arrivals.append(job(n,v,time,early,due,rng.randint(2,5),rng.randint(1,5)));prior.append(n);n+=1
        events.append(dict(time=time,cancel=cancels,arrivals=arrivals))
    return dict(initial=dict(spec=spec,requests=jobs,plan=plan),events=events)


def materialize(row):
    obj=day(row['generator_seed'],row['area'],row['variant']);require(digest(obj)==row['hash'],'day drift')
    return obj


def freeze():
    rows=[]
    for split,areas,size,base,seeds in [('dev',['dc','bremen'],12,360100,[3217,6569]),('holdout',['luxembourg','vaduz'],24,640200,[12269,23117,42139])]:
        for i in range(size):
            area=areas[i%2];seed=base+i;variant=i//2
            obj=day(seed,area,variant);d0=State(obj['initial'],table(area)).finish()['meters']
            k=len(obj['events'])*(len(obj['initial']['requests'])-1+sum(len(b['arrivals']) for b in obj['events']))
            rows.append(dict(id=f'{split}-{i+1:02}',area=area,split=split,generator_seed=seed,variant=variant,policy_seeds=seeds,K=k,D0=d0,hash=digest(obj)))
    files=['bench/road/'+p for p in ('build.py','days.py','ledger.py','data/sources.json')]+['src/dynamic.rs','bench/dynamic/sim.py']
    doc=dict(version=1,budget_ms=100,time_epsilon_minutes=1e-9,units='integer milliseconds and millimeters per directed path; minutes in ledger; executed meters',
             score='R+(C+D/(D+D0))/(K+1)',example=['dev-02',3217],sources=SOURCES,
             attribution='© OpenStreetMap contributors, ODbL 1.0; Geofabrik 2026-12-11 extracts',
             protocol={p:sha(ROOT/p) for p in files},episodes=rows)
    with (ROOT/'wave6.json').open('x') as f:json.dump(doc,f,indent=2);f.write('\n')

if __name__=='__main__':freeze()
