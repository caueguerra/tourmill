"""Predeclare fresh physical and commercial draws. No solver invocation."""
import datetime as dt
import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'bench/economics'))
import scenarios as base
from scenarios import PROFILES, AREAS, LOW, FLOORS, State, digest, sha, require, table
from oracle import quote

WORK = ROOT/'src/service/target'
MANIFEST = ROOT/'wave6c.json'
VIEWS = ('nominal', 'no_disruption', 'no_overtime', 'neither')
HYBRIDS = ('hybrid75', 'hybrid100', 'hybrid125')


def generate(row):
    obj = base.day(row)
    if row['split'] == 'stress':
        # Purchased dedicated backstop, one finite single-use slot per parcel.
        roads = table(row['area'])
        rng = random.Random(row['reservation_seed'])
        rates = row['rates']
        for b in obj['events']:
            b['slots'] = len(b['arrivals'])
            for j in b['arrivals']:
                v = j['vertex']
                pickup = b['time'] + 3
                start = max(j['open'], pickup + roads['ms'][0][v]/60000)
                fee = rates['base_fee'] + rng.randint(0,250) + round(roads['mm'][0][v]*rates['quote_km']/1e6)
                j.update(mandatory=True, eligible=True, penalty=0, due=max(j['due'],math.ceil(start)),
                         quote=dict(fee=fee,valid_until=b['time']+2,pickup=pickup,start=start,capacity=5))
    return obj


def materialize(row):
    obj = generate(row)
    require(digest(obj)==row['hash'], 'day drift')
    return obj


def freeze():
    old = json.loads((ROOT/'wave6b.json').read_text())
    rows = []
    for split, reps, n, offset in [('dev',1,2,0),('sealed',2,3,100),('stress',1,3,200)]:
        for rep in range(reps):
            for p,profile in enumerate(PROFILES):
                for i,area in enumerate(AREAS):
                    key = offset + rep*12 + p*4 + i
                    rng = random.Random(7300000+key)
                    expensive = profile=='expensive'
                    rates = dict(km=rng.choice([49,68,88] if split=='dev' else [44,59,77,96]),
                                 hour=rng.choice([2640,3540] if split=='dev' else [2460,3180,3960]),
                                 sunk_until=rng.choice([165,185,205]), churn=rng.choice([80,180,280]),
                                 base_fee=rng.randint(1250,1850) if expensive else rng.randint(360,730),
                                 quote_km=rng.randint(140,210) if expensive else rng.randint(60,120),cutoff=228)
                    row = dict(id=f'svc-{split}-{key:03}',date=str(dt.date(2027,1,1)+dt.timedelta(days=key)),
                               area=area,profile=profile,split=split,rates=rates,rate_seed=7300000+key,
                               demand_seed=7100000+key,cost_seed=7200000+key,reservation_seed=7400000+key,
                               policy_seeds=[8100000+key*10+s for s in range(n)],active=5+(i+p+rep)%2,
                               reserve=1+(i+rep)%2,slack=rng.randint(0,8))
                    obj = generate(row)
                    State(obj['initial'],table(area)).finish()
                    require(any(j['margin']<=LOW for b in obj['events'] for j in b['arrivals']), 'no low work')
                    for b in obj['events']:
                        must = [j for j in b['arrivals'] if j['mandatory']]
                        require(0<len(must)<=b['slots'] and all(quote(j,b['time'],obj['initial']['spec'],rates,table(area)) for j in must),'no recourse')
                    row['hash'] = digest(obj)
                    rows.append(row)
    seeds = [s for r in rows for s in r['policy_seeds']]
    require(len(seeds)==len(set(seeds)) and not set(seeds).intersection(s for r in old['episodes'] for s in r['policy_seeds']), 'seed collision')
    sources = list(old['protocol']) + ['wave6b.json','src/economics/search.rs','bench/road/data/sources.json',
             'bench/dynamic/generate.py','wave5.json','src/service/Cargo.toml','src/service/Cargo.lock',
             'src/service/main.rs','src/service/hybrid.rs','bench/service/design.py','bench/service/score.py',
             'bench/service/measure.py','bench/service/final.py','bench/service/checks.py',
             '.auto/measure.sh','.auto/checks.sh','.auto/hooks/after.sh','.auto/config.json']
    doc = dict(version=1, attribution=old['attribution'], roads=old['roads'],budget_ms=100,policy_stride=104729,
               views=VIEWS, profile_min=FLOORS,low_margin_max=LOW,low_min=0.60,relative_floor_pp=1,
               hybrids=HYBRIDS,bootstrap_seed=7600001,draws=10000,example=[rows[5]['id'],rows[5]['policy_seeds'][0]],
               protocol={p:sha(ROOT/p) for p in sources}, episodes=rows)
    with MANIFEST.open('x') as f:
        json.dump(doc,f,indent=2);f.write('\n')


if __name__=='__main__':freeze()
