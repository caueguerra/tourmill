"""Road benchmark. Solver input contains no generator state or hidden vertices."""
import copy
import json
import math
import statistics as st
import struct
import subprocess as sp
import sys
from days import WORK, ROOT, State, table, materialize, sha, require
from run import encode, decision, history

DOC=json.loads((ROOT/'wave6.json').read_text())
DEV=[r for r in DOC['episodes'] if r['split']=='dev']
for path,h in DOC['protocol'].items():require(sha(ROOT/path)==h,'protocol drift '+path)
require(DOC['budget_ms']==100 and len(DEV)==12,'wrong protocol')


def payload(state,seed):
    # Common transport: serialize only already-public pairs. No area, OSM
    # identifiers, raw table indices or future size. CLI times materialization.
    prefix=encode(state,seed)
    keys=[state.jobs[i]['vertex'] for i in range(len(state.jobs))]
    pack=struct.Struct('<'+str(len(keys))+'I').pack
    return prefix+b''.join(pack(*(state.table[unit][a][b] for b in keys)) for unit in ('ms','mm') for a in keys)


def play(row,seed,exe=None,mode='policy',record=None,trace=False):
    episode=materialize(row);initial=episode['initial'];state=State(initial,table(row['area']))
    decisions=[];frames=[]
    if record is not None:require(len(record)==len(episode['events']),'partial day')
    for i,batch in enumerate(episode['events']):
        effective=state.reveal(batch)
        if record is None:
            plan,a,r,ms=decision(exe,mode,payload(state,seed+i*104729))
        else:
            item=record[i];plan,a,r,ms=copy.deepcopy([item[k] for k in ('plan','accepted','rejected','latency_ms')])
            require(0<ms<100,'late stored decision')
        if trace:
            frame=dict(time=batch['time'],trucks=state.snapshot(),previous=copy.deepcopy(state.plan),arrivals=batch['arrivals'],
                       cancel_requested=batch['cancel'],canceled=effective,completed=sorted(state.completed))
        changes=state.decide(plan,a,r)
        entry=dict(plan=copy.deepcopy(plan),accepted=a,rejected=r,latency_ms=ms,disrupted=changes)
        if record is not None:require(entry==record[i],'decision drift')
        decisions.append(entry)
        if trace:frames.append(dict(frame,**entry,schedule=copy.deepcopy(state.schedule)))
    stats=state.finish()
    require(stats['accepted']==stats['completed']+stats['canceled_after_accept'] and 0<=stats['disrupted_stops']<=row['K'],'accounting')
    result=dict(day=row['id'],seed=seed,decisions=decisions,stats=stats)
    if trace:result.update(initial=initial,frames=frames,executed=state.log)
    return result


def score(results,rows):
    expected=[(r['id'],s) for r in rows for s in r['policy_seeds']]
    require([(t['day'],t['seed']) for t in results]==expected,'incomplete panel')
    k=sum(r['K']*len(r['policy_seeds']) for r in rows);d0=sum(r['D0']*len(r['policy_seeds']) for r in rows)
    totals={name:sum(x['stats'][name] for x in results) for name in results[0]['stats']}
    c=totals['disrupted_stops'];d=totals['meters'];rejected=totals['rejected']
    times=sorted(x['latency_ms'] for t in results for x in t['decisions'])
    require(len(times)==10*len(expected) and 0<times[0]<=times[-1]<100 and 0<=c<=k and d0>0 and d>=0,'panel integrity')
    totals.update(road_dispatch_score=rejected+(c+d/(d+d0))/(k+1),p50_ms=st.median(times),
                  p95_ms=times[math.ceil(.95*len(times))-1],max_ms=times[-1],deadline_misses=0,
                  acceptance_pct=100*totals['accepted']/totals['requests_offered'])
    return totals


def by_area(results,rows):
    return {area:score([x for x in results if x['day'] in ids],[r for r in rows if r['id'] in ids])
            for area in sorted({r['area'] for r in rows}) for ids in [{r['id'] for r in rows if r['area']==area}]}


def measure():
    import shutil
    log=history();n=len(log)+1
    require(251<=n<=300 and json.load(open(ROOT/'.auto/config.json'))['maxIterations']==50,'cap')
    out=WORK/str(n);out.mkdir();exe=out/'road_dispatch'
    shutil.copy2(WORK/'build/release/road_dispatch',exe)
    (out/'source').write_text(sha(ROOT/'src/road/candidate.rs'))
    prev=[x for x in log[250:] if x['status']=='keep']
    def panel(label,mode):
        results=[]
        with (out/(label+'.jsonl')).open('x') as f:
            for row in DEV:
                for seed in row['policy_seeds']:
                    t=play(row,seed,exe,mode);results.append(t);print(json.dumps(t,separators=(',',':')),file=f,flush=True)
                    print(label,row['id'],seed,t['stats'],flush=True)
        return results
    results=panel('primary','policy');stats=score(results,DEV);veto=[]
    if not prev:
        control=panel('wave5','wave5');cheap=panel('insertion','insertion')
        require(all(a['stats']==b['stats'] for a,b in zip(results,control)),'initial control mismatch')
        require(0<stats['rejected']<stats['requests_offered'] and stats['completed']>0,'unusable scale')
        (out/'controls.json').write_text(json.dumps({k:dict(metrics=score(p,DEV),areas=by_area(p,DEV)) for k,p in [('wave5',control),('insertion',cheap)]},indent=2))
    elif stats['road_dispatch_score']<min(x['metric'] for x in prev):
        inc=prev[-1];old=WORK/str(inc['run'])/'road_dispatch';arms=[[],[]]
        for i,row in enumerate(DEV):
            for j,seed in enumerate(row['policy_seeds']):
                for idx in ((0,1) if (i+j)%2 else (1,0)):
                    arms[idx].append(play(row,seed,[old,exe][idx]))
        (out/'paired.json').write_text(json.dumps(arms,separators=(',',':')))
        a,b=[score(x,DEV) for x in arms];stats['paired_gain']=a['road_dispatch_score']-b['road_dispatch_score']
        stats['paired_completed_gain']=b['completed']-a['completed']
        if stats['paired_gain']<=1e-13:veto.append('unconfirmed paired win')
    areas=by_area(results,DEV)
    for area,values in areas.items():stats[area+'_completed']=values['completed']
    (WORK/'veto').write_text(', '.join(veto));(out/'metrics.json').write_text(json.dumps(dict(metrics=stats,areas=areas)))
    for k,v in stats.items():print(f'METRIC {k}={v:.15f}')

if __name__=='__main__':measure()
