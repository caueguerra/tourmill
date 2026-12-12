"""Fresh synthetic economic days on read-only, directed OSM infrastructure."""
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'bench/road'))
from days import State, table, digest, require, sha, SOURCES

WORK = ROOT / 'src/economics/target'
PROFILES = ('urgent', 'dense', 'expensive')
AREAS = ('dc', 'bremen', 'luxembourg', 'vaduz')
FLOORS = dict(urgent=0.76, dense=0.65, expensive=0.72)
LOW = 1250


def day(row):
    rng = random.Random(row['demand_seed'])
    money = random.Random(row['cost_seed'])
    profile = row['profile']
    g = table(row['area'])
    rates = row['rates']
    active = row['active']
    fleet = active + row['reserve']
    spec = dict(fleet=fleet, capacity=18, close=300, reload=5, depot=0)
    pool = rng.sample(range(1, len(g['xy'])), len(g['xy'])-1)
    if profile == 'dense':
        # Higher density around the depot, with independent random assignment.
        pool.sort(key=lambda v: g['ms'][0][v]+g['ms'][v][0])
        pool = pool[:164]
        rng.shuffle(pool)
    def job(i,v,t,a,b):
        return dict(id=i,vertex=v,xy=g['xy'][v],release=t,open=a,due=b,
                    demand=rng.randint(1,2 if not t else 5),service=rng.randint(2,5))
    jobs=[dict(id=0,vertex=0,xy=g['xy'][0],release=0,open=0,due=300,demand=0,service=0,margin=0)]
    plan=[[[]] for _ in range(fleet)]
    x,y=g['xy'][0]
    ids=sorted([pool.pop() for _ in range(8*active)],key=lambda v:math.atan2(g['xy'][v][1]-y,g['xy'][v][0]-x))
    for i in range(active):
        t=0
        for k in range(1+int(i%3==0)):
            remaining=ids[i*8:i*8+8] if not k else [pool.pop() for _ in range(4)]
            u=0;trip=[]
            while remaining:
                v=min(remaining,key=lambda v:g['ms'][u][v]);remaining.remove(v)
                t+=g['ms'][u][v]/60000;u=v
                j=job(len(jobs),v,0,max(0,int(t)-12),math.ceil(t)+rng.randint(8,26))
                j['margin']=money.randint(1000,1800);trip.append(j['id']);jobs.append(j);t+=j['service']
            plan[i].append(trip);t+=g['ms'][u][0]/60000+5
    events=[];n=len(jobs);prior=[]
    for b in range(9):
        t=12+b*21+rng.randrange(4)
        count=rng.randint(10,13) if b%3==0 else rng.randint(6,9)
        cancels=rng.sample(prior,min(len(prior),rng.randrange(1,4)))
        prior=[v for v in prior if v not in cancels]
        mandatory=rng.randrange(count);offers=[]
        for idx in range(count):
            v=pool.pop();a=t+rng.randint(0,18)
            width=rng.randint(13,29) if profile=='urgent' else rng.randint(20,45)
            j=job(n,v,t,a,a+width+row['slack'])
            must=idx==mandatory
            lo,hi={'urgent':(2100,5200),'dense':(550,1350),'expensive':(1000,2950)}[profile]
            # Occasional low-margin work in every geography and profile.
            margin=money.randint(600,1150) if money.random()<0.16 else money.randint(lo,hi)
            j.update(mandatory=must,margin=margin,penalty=0 if must else money.choice([0,150,300,600]),
                     eligible=must or (j['demand']<=4 and money.random()<0.82))
            pickup=t+(3 if must else money.randint(3,29))
            start=max(a,pickup+g['ms'][0][v]/60000)
            if must:j['due']=max(j['due'],math.ceil(start))
            if j['eligible']:
                fee=rates['base_fee']+money.randint(0,250)+round(g['mm'][0][v]*rates['quote_km']/1e6)
                j['quote']=dict(fee=fee,valid_until=t+2,pickup=pickup,start=start,capacity=5)
            else:j['quote']=None
            offers.append(j);prior.append(n);n+=1
        events.append(dict(time=t,arrivals=offers,cancel=cancels,slots=rng.randint(2,4)))
    return dict(initial=dict(spec=spec,requests=jobs,plan=plan),events=events,rates=rates)


def materialize(row):
    obj=day(row);require(digest(obj)==row['hash'],'economic day changed');return obj


def freeze():
    rows=[]
    for split,reps,seeds,offset in [('dev',1,[10831,18133],0),('sealed',2,[27239,37423,46703],1000)]:
        for rep in range(reps):
            for k,profile in enumerate(PROFILES):
                for i,area in enumerate(AREAS):
                    idx=rep*12+4*k+i;key=offset+idx
                    cost_rng=random.Random(610010+key)
                    km=cost_rng.choice([47,65,84] if not offset else [42,56,74,94])
                    rates=dict(km=km,hour=cost_rng.choice([2700,3600] if not offset else [2400,3150,3900]),
                               sunk_until=cost_rng.choice([165,185,205]),churn=cost_rng.choice([75,175,275]),
                               base_fee=cost_rng.randint(1250,1850) if profile=='expensive' else cost_rng.randint(360,730),
                               quote_km=cost_rng.randint(140,210) if profile=='expensive' else cost_rng.randint(60,120),cutoff=228)
                    row=dict(id=f'econ-{split}-{idx:02}',area=area,profile=profile,rates=rates,
                             active=5+(i+k+rep)%2,reserve=1+(i+rep)%2,slack=cost_rng.randint(0,8),split=split,
                             demand_seed=1300010+key,cost_seed=2300010+key,policy_seeds=seeds)
                    obj=day(row);row['hash']=digest(obj)
                    State(obj['initial'],table(area)).finish()
                    for batch in obj['events']:
                        required=[j for j in batch['arrivals'] if j['mandatory']]
                        require(len(required)==1 and batch['slots']>=1 and all(j['quote']['start']<=j['due'] and j['quote']['pickup']<=rates['cutoff'] and j['quote']['start']+j['service']<=300 for j in required),'no recourse')
                    rows.append(row)
    sources=['bench/road/ledger.py','bench/road/days.py','bench/dynamic/sim.py','bench/dynamic/run.py',
             'src/road/build.rs','src/road/candidate.rs','src/dynamic.rs','bench/economics/scenarios.py',
             'bench/economics/oracle.py','bench/economics/panel.py','src/economics/main.rs','src/economics/controls.rs']
    doc=dict(version=1,currency='USD cents',roads={a:v['table_sha256'] for a,v in SOURCES.items()},
             attribution='© OpenStreetMap contributors, ODbL 1.0 via Geofabrik; reused geography, synthetic demand and costs',
             budget_ms=100,profile_min=FLOORS,low_margin_max=LOW,low_min=0.60,relative_floor_pp=4,
             protocol={p:sha(ROOT/p) for p in sources},example=['econ-dev-04',10831],episodes=rows)
    with (ROOT/'wave6b.json').open('x') as f:json.dump(doc,f,indent=2);f.write('\n')

if __name__=='__main__':freeze()
