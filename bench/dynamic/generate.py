"""Synthetic dispatch days v1. No data from any earlier wave."""
import math
import random
import json
from sim import State, ROOT, digest, require, sha


def day(seed, geography, variant):
    rng=random.Random(seed)
    cap=18
    active=5+variant%2
    fleet=active+1+(variant//2)%2
    close=435
    spec=dict(fleet=fleet,capacity=cap,close=close,reload=6,depot=0)
    jobs=[dict(id=0,xy=[0,0],release=0,open=0,due=close,service=0,demand=0)]
    plan=[[[]] for _ in range(fleet)]
    centers=[(rng.uniform(14,35),rng.random()*math.tau) for _ in range(5)]
    def xy():
        if geography=='clustered' or (geography=='mixed' and rng.random()<0.5):
            r,a=rng.choice(centers);x=r*math.cos(a)+rng.gauss(0,4);y=r*math.sin(a)+rng.gauss(0,4)
        else:
            r=math.sqrt(rng.random())*39;a=rng.random()*math.tau;x=r*math.cos(a);y=r*math.sin(a)
        return [round(x,3),round(y,3)]
    # Construct the initial routes by angular sweep then derive service windows.
    coords=sorted([xy() for _ in range(active*8)],key=lambda z:math.atan2(z[1],z[0]))
    for i in range(active):
        t=0
        for trip in range(1+int(i%3==0)):
            points=coords[8*i:8*i+8] if trip==0 else [xy() for _ in range(4)]
            stops=[];last=[0,0]
            while points:
                pt=min(points,key=lambda z:math.dist(last,z));points.remove(pt)
                t+=math.dist(last,pt);last=pt;service=rng.randint(2,5)
                start=max(0,int(t)-rng.randint(0,24))
                window=rng.randint(12,52)
                stops.append(len(jobs));jobs.append(dict(id=len(jobs),xy=pt,open=start,due=min(close,math.ceil(t)+window),
                    release=0,service=service,demand=rng.randint(1,2)))
                t+=service
            t+=math.dist(last,[0,0])+spec['reload']
            plan[i].append(stops)
    initial=dict(spec=spec,requests=jobs,plan=plan)
    events=[];pool=list(range(1,len(jobs)));n=len(jobs)
    for b in range(10):
        time=15+b*29+rng.randint(0,5)
        count=(rng.randint(4,7) if b%3 else rng.randint(10,15)) + (variant%3)
        if variant%2: count=rng.randint(6,10)
        cancel=rng.sample(pool,min(len(pool),rng.randint(0,1+variant%3)))
        pool=[v for v in pool if v not in cancel]
        arrivals=[]
        for _ in range(count):
            pos=xy();early=time+rng.randint(0,48)
            width=rng.randint(28,78)+(variant%2)*24
            due=min(close-3,early+width)
            arrivals.append(dict(id=n,xy=pos,service=rng.randint(2,6),demand=rng.randint(1,5),release=time,open=early,due=due))
            pool.append(n);n+=1
        events.append(dict(time=time,cancel=cancel,arrivals=arrivals))
    return dict(initial=initial,events=events)


def materialize(row):
    obj=day(row['generator_seed'],row['geography'],row['variant'])
    require(digest(obj)==row['hash'],'episode drift')
    return obj


def freeze():
    rows=[]
    for split,size in [('dev',12),('holdout',24)]:
        for i in range(size):
            g=['clustered','dispersed','mixed'][i%3];v=i//3
            seed=(701000 if split=='dev' else 921000)+i
            obj=day(seed,g,v)
            state=State(obj['initial']);d0=state.finish()['distance']
            k=len(obj['events'])*(len(obj['initial']['requests'])-1+sum(len(b['arrivals']) for b in obj['events']))
            rows.append(dict(id=f'{split}-{i+1:02}',split=split,geography=g,variant=v,generator_seed=seed,
                      policy_seeds=[1009,2003] if split=='dev' else [3209,4513,5651],hash=digest(obj),K=k,D0=d0))
    doc=dict(version=1,generator_sha256=sha(ROOT/'bench/dynamic/generate.py'),time_limit_ms=100,
             tolerance=1e-9,score='R+(C+D/(D+D0))/(K+1)',example=['dev-03',1009],episodes=rows)
    with (ROOT/'wave5.json').open('x') as f:json.dump(doc,f,indent=2);f.write('\n')

if __name__=='__main__':freeze()
