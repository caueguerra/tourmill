"""Durable post-cap evaluation. Audit uses no solver processes."""
import fcntl
import hashlib
import json
import os
import random
import statistics as st
import subprocess as sp
import sys
from measure import ROOT, WORK, DOC, DEV, require, sha, history, play, score, by_area, table

OUT=ROOT/'report/wave6'
ROWS=[x for x in DOC['episodes'] if x['split']=='holdout']
METHODS=['insertion','wave5','champion']


def read(path):return [json.loads(line) for line in path.read_text().splitlines()]


def durable(f,item):
    print(json.dumps(item,separators=(',',':')),file=f,flush=True);os.fsync(f.fileno())


def order():
    for i,row in enumerate(ROWS):
        for j,seed in enumerate(row['policy_seeds']):
            k=(i+j)%3
            for name in METHODS[k:]+METHODS[:k]:yield row['id'],seed,name


def evidence():
    issued=[tuple(x) for x in read(OUT/'issued.jsonl')];raw=read(OUT/'raw.jsonl')
    require(issued==list(order())[:len(issued)] and len(set(issued))==len(issued),'journal mismatch')
    keys=[(x['day'],x['seed'],x['method']) for x in raw]
    require(len(set(keys))==len(keys) and set(keys)<=set(issued),'orphan or duplicate results')
    return issued,dict(zip(keys,raw))


def replay(selected):
    name,seed=DOC['example'];row=next(r for r in DEV if r['id']==name)
    item=next(x for x in read(selected/'primary.jsonl') if (x['day'],x['seed'])==(name,seed))
    trace=play(row,seed,record=item['decisions'],trace=True)
    path=WORK/(row['area']+'.paths.json');require(sha(path)==DOC['sources'][row['area']]['paths_sha256'],'geometry drift')
    g=json.loads(path.read_text());matrix=table(row['area']);vertices=g['vertices']
    jobs=trace['initial']['requests']+[a for frame in trace['frames'] for a in frame['arrivals']]
    geometry={}
    def attach(event):
        if not event or event['kind']!='travel':return
        a,b=event['origin'],event['dest'];key=f'{a}:{b}';event['geometry']=key
        if key in geometry:return
        src,dst=jobs[a]['vertex'],jobs[b]['vertex'];legs=g['paths'][src][dst]
        points=[matrix['xy'][src]]+[vertices[u] for u,_ in legs];ms=[t for _,t in legs]
        require(points[-1]==matrix['xy'][dst] and sum(ms)==matrix['ms'][src][dst],'wrong path')
        geometry[key]=dict(coordinates=points,edge_ms=ms)
    for frame in trace['frames']:
        for events in frame['schedule']:
            for e in events:attach(e)
        for truck in frame['trucks']:
            event=truck['lock'];attach(event)
            if event and event['kind']=='travel':
                data=geometry[event['geometry']];dt=(frame['time']-event['start'])*60000
                for i,duration in enumerate(data['edge_ms']):
                    if dt<=duration+1e-6:
                        truck['xy']=[u+(v-u)*dt/duration for u,v in zip(*data['coordinates'][i:i+2])];break
                    dt-=duration
                require(truck['xy'] is not None,'missing lock position')
    for events in trace['executed']:
        for e in events:attach(e)
    trace.update(version='tourmill.road.v1',geometry=geometry,attribution=DOC['attribution'],
                 units=dict(xy='WGS84 longitude, latitude degrees',time='minutes',distance='meters',latency_ms='ms',edge_ms='ms'))
    with (OUT/'development-replay.json').open('x') as f:durable(f,trace)


def compare(a,b):
    def key(x):return tuple(x['stats'][k] for k in ('rejected','disrupted_stops','meters'))
    delta=[(key(x)>key(y))-(key(x)<key(y)) for x,y in zip(a,b)]
    effects={}
    for field in ['accepted','completed','canceled_after_accept','disrupted_stops','meters','drive_seconds','wait_seconds','active_vehicles']:
        ds=[y['stats'][field]-x['stats'][field] for x,y in zip(a,b)]
        days=[st.mean(ds[i:i+3]) for i in range(0,len(ds),3)];rng=random.Random(6021)
        boot=sorted(sum(rng.choices(days,k=len(days)))/len(days) for _ in range(10000))
        effects[field]=dict(mean=st.mean(days),ci95=[boot[249],boot[9749]])
    return dict(wtl=[delta.count(v) for v in [1,0,-1]],effects=effects)


def audit():
    meta=json.loads((OUT/'meta.json').read_text());issued,raw=evidence()
    for path,h in meta['protocol'].items():require(sha(ROOT/path)==h,'source drift '+path)
    panels={m:[] for m in METHODS};rows={r['id']:r for r in ROWS};fail=[]
    for key in order():
        day,seed,method=key;x=raw.get(key)
        if not x or 'error' in x:
            fail.append([*key,x['error'] if x else ('missing result' if key in issued else 'unissued')]);continue
        y=play(rows[day],seed,record=x['decisions']);require(y['stats']==x['stats'],'audit mismatch');panels[method].append(y)
    groups={'all':ROWS,**{a:[r for r in ROWS if r['area']==a] for a in sorted({r['area'] for r in ROWS})}}
    summary=dict(failures=fail,groups={});lines=['# Wave 6A · static road dispatch','',DOC['attribution']+' · [License](https://www.openstreetmap.org/copyright) · [Rebuild and limits](../../bench/road/README.md)','', 'Synthetic demand, not measured customer activity. All times in the latency columns are milliseconds. Drive/wait are seconds. Each area has 12 days × 3 seeds. Incomplete panels have no score.']
    for area,group in groups.items():
        info=dict(methods={},paired={});summary['groups'][area]=info
        ids={r['id'] for r in group};data={k:[x for x in arr if x['day'] in ids] for k,arr in panels.items()}
        lines+=['',f'## {area}','','| Policy | Offers | Accepted | Rejected | Delivered | Canceled | Changes | Truck-days | Meters | Drive / wait | p50 / p95 / max | Misses |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        for method,arr in data.items():
            if len(arr)!=len(group)*3:info['methods'][method]=dict(valid=len(arr));continue
            v=score(arr,group);info['methods'][method]=v
            fields=' | '.join(str(v[k]) for k in ('requests_offered','accepted','rejected','completed','canceled_after_accept','disrupted_stops','active_vehicles'))
            lines.append(f"| {method} | {fields} | {v['meters']:.1f} | {v['drive_seconds']:.1f} / {v['wait_seconds']:.1f} | {v['p50_ms']:.2f} / {v['p95_ms']:.2f} / {v['max_ms']:.2f} | {v['deadline_misses']} |")
        lines+=['','Champion minus control, paired mean per day [day-clustered bootstrap 95% interval]. W/T/L compares rejection, churn, then meters.']
        for name in METHODS[:2]:
            if not all('road_dispatch_score' in info['methods'][m] for m in (name,'champion')):continue
            comp=compare(data[name],data['champion']);info['paired'][name]=comp
            lines+=['',f"### vs {name}: {comp['wtl']}",'']
            for k,z in comp['effects'].items():lines.append(f"- {k}: {z['mean']:+.3f} [{z['ci95'][0]:+.3f}, {z['ci95'][1]:+.3f}]")
    lines+=['',f'{len(fail)} rejected/missing episodes. See [summary](summary.json), [journal](issued.jsonl), [raw decisions](raw.jsonl), [development replay](development-replay.json).', 'Offline verification: `python3 bench/road/final.py audit`. Never reissue a journaled key. No Wave 7.']
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');(OUT/'README.md').write_text('\n'.join(lines)+'\n');print('errors',fail)


def main():
    mode=sys.argv[1] if len(sys.argv)>1 else 'start';require(mode in ('start','--continue-unissued','audit'),'mode')
    if mode=='start':OUT.mkdir()
    lock=(OUT/'lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(len(set(order()))==216 and len(ROWS)==24,'protocol')
    if mode=='audit':audit();return
    log=history();require([x['run'] for x in log]==list(range(1,301)),'cap')
    keeps=[x for x in log[250:] if x['status']=='keep'];winner=keeps[-1]['run'];base=keeps[0]['run']
    require(keeps[-1]['metric']==min(e['metric'] for e in keeps),'not the selected solver')
    chosen=WORK/str(winner);require((chosen/'source').read_text()==sha(ROOT/'src/road/candidate.rs'),'winner mismatch')
    require(not sp.check_output(['git','status','--porcelain','--','src','wave6.json','bench/road']),'dirty solver')
    tag='tourmill-wave6-champion'
    if mode=='start':sp.run(['git','tag',tag,'HEAD'],check=True)
    programs={name:WORK/str(winner if name=='champion' else base)/'road_dispatch' for name in METHODS}
    files=['wave6.json','src/dynamic.rs','src/bin/road_dispatch.rs','bench/dynamic/sim.py','bench/dynamic/run.py']
    files+=[str(p.relative_to(ROOT)) for folder in ('bench/road','src/road') for p in (ROOT/folder).rglob('*') if p.is_file() and p.suffix in ('.rs','.toml','.lock','.py','.json')]
    meta=dict(winner=winner,baseline=base,tag=sp.check_output(['git','rev-parse',tag],text=True).strip(),protocol={k:sha(ROOT/k) for k in sorted(files)},binaries={k:sha(p) for k,p in programs.items()})
    if mode=='start':
        with (OUT/'meta.json').open('x') as f:durable(f,meta)
        for name in ('issued','raw'):(OUT/(name+'.jsonl')).touch(exist_ok=False)
    else:require(json.loads((OUT/'meta.json').read_text())==meta,'metadata drift')
    issued,_=evidence()
    if not (OUT/'development-replay.json').exists():replay(chosen)
    with (OUT/'issued.jsonl').open('a') as gate,(OUT/'raw.jsonl').open('a') as out:
        for day,seed,method in list(order())[len(issued):]:
            durable(gate,[day,seed,method]);row=next(r for r in ROWS if r['id']==day)
            try:result=play(row,seed,programs[method],'policy' if method=='champion' else method)
            except Exception as exc:result=dict(day=day,seed=seed,error=repr(exc))
            durable(out,dict(result,method=method));print(day,seed,method,result.get('error','verified'))
    audit();print('REPORT COMPLETE')

if __name__=='__main__':main()
