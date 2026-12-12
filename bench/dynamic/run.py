"""Fresh process per decision. No problem-dependent work outside caller clock."""
import copy
import json
import math
import os
import select
import statistics as st
import subprocess as sp
from generate import materialize
from sim import State, ROOT, digest, require, sha

WORK=ROOT/'target/dispatch'
DOC=json.loads((ROOT/'wave5.json').read_text())
require(DOC['generator_sha256']==sha(ROOT/'bench/dynamic/generate.py') and DOC['time_limit_ms']==100,'protocol drift')
DEV=[r for r in DOC['episodes'] if r['split']=='dev']


def encode(state, seed):
    spec=state.spec
    fields=[seed,state.now,spec['close'],spec['reload'],spec['capacity'],len(state.trucks),len(state.jobs)]
    def seq(xs):fields.extend([len(xs),*xs])
    for i in range(len(state.jobs)):
        job=state.jobs[i];fields.extend([*job['xy'],job['release'],job['open'],job['due'],job['service'],job['demand']])
    seq(sorted(state.new));seq(sorted(state.canceled))
    for truck,trips in zip(state.snapshot(),state.plan):
        lock=truck['lock'] or {}
        fields.extend([truck['node'],truck['available'],truck['load'],{'travel':1,'service':2}.get(lock.get('kind'),0),lock.get('end',0)])
        seq(truck['onboard']);fields.append(len(trips))
        for r in trips:seq(r)
    return (' '.join(map(str,fields))+'\n').encode()


def decision(exe,mode,payload):
    with sp.Popen([exe,mode],stdin=sp.PIPE,stdout=sp.PIPE,cwd=WORK,env={},bufsize=0) as proc:
        try:
            require(proc.stdin.write(payload)==len(payload),'short write');proc.stdin.close();proc.stdin=None
            require(select.select([proc.stdout],[],[],2)[0] and proc.stdout.readline()==b'READY\n','startup')
            output,_=proc.communicate(timeout=0.15)
        except BaseException:
            proc.kill();proc.wait();raise
    require(proc.returncode==0,'policy exit')
    header,a,r,*lines,end=output.decode().splitlines()
    ns=int(header);require(0<ns<100_000_000, f'deadline missed {ns} ns')
    require(end=='END' and a.split()[0]=='A' and r.split()[0]=='R','malformed response')
    plan=[]
    for idx,line in enumerate(lines):
        tokens=list(map(int,line.split()));require(tokens[0]==idx and tokens[1]>0,'truck order')
        cursor=2;trips=[]
        for _ in range(tokens[1]):
            length=tokens[cursor];cursor+=1;require(length>=0,'negative trip size')
            trips.append(tokens[cursor:cursor+length]);cursor+=length
        require(cursor==len(tokens),'malformed trips');plan.append(trips)
    return plan,list(map(int,a.split()[1:])),list(map(int,r.split()[1:])),ns/1e6


def play(row,seed,exe=None,mode='policy',record=None,trace=False):
    episode=materialize(row);initial=episode['initial'];state=State(initial)
    decisions=[];frames=[]
    if record is not None:require(len(record)==len(episode['events']),'partial episode')
    for i,batch in enumerate(episode['events']):
        effective=state.reveal(batch)
        payload=encode(state,seed+i*104729)
        if record is None:
            plan,a,r,ms=decision(exe,mode,payload)
        else:
            item=record[i];plan,a,r,ms=copy.deepcopy([item[k] for k in ('plan','accepted','rejected','latency_ms')])
            require(0<ms<100,'late stored decision')
        if trace:
            frame=dict(time=batch['time'],trucks=state.snapshot(),previous=copy.deepcopy(state.plan),
                       arrivals=batch['arrivals'],cancel_requested=batch['cancel'],canceled=effective,
                       completed=sorted(state.completed),canceled_to_date=sorted(state.canceled))
        changes=state.decide(plan,a,r)
        decision_row=dict(plan=copy.deepcopy(plan),accepted=a,rejected=r,latency_ms=ms,disrupted=changes)
        if record is not None:require(decision_row==record[i],'decision mismatch')
        decisions.append(decision_row)
        if trace:
            frame.update(decision_row,schedule=copy.deepcopy(state.schedule));frames.append(frame)
    stats=state.finish()
    require(stats['disrupted_stops']<=row['K'] and stats['accepted']==stats['completed']+stats['canceled_after_accept'],'accounting')
    result=dict(day=row['id'],seed=seed,decisions=decisions,stats=stats)
    if trace:
        result.update(version='tourmill.dispatch.v1',units=dict(time='minutes',distance='distance units',speed=1,latency='ms'),
                      initial=initial,frames=frames,executed=state.log,completed_ids=sorted(state.completed))
    return result


def score(results,rows):
    expected=[(r['id'],s) for r in rows for s in r['policy_seeds']]
    require([(t['day'],t['seed']) for t in results]==expected,'wrong split, order or missing day')
    k=sum(r['K']*len(r['policy_seeds']) for r in rows);d0=sum(r['D0']*len(r['policy_seeds']) for r in rows)
    totals={key:sum(x['stats'][key] for x in results) for key in results[0]['stats']}
    c=totals['disrupted_stops'];d=totals['distance'];rejected=totals['rejected']
    times=sorted(b['latency_ms'] for t in results for b in t['decisions'])
    require(len(times)==10*len(expected) and 0<times[0]<=times[-1]<100 and 0<=c<=k and d0>0,'panel integrity')
    totals.update(dispatch_score=rejected+(c+d/(d+d0))/(k+1),p50_ms=st.median(times),
                  p95_ms=times[math.ceil(.95*len(times))-1],max_ms=max(times),deadline_misses=0)
    return totals


def history():return [x for x in map(json.loads,(ROOT/'.auto/log.jsonl').read_text().splitlines()) if 'run' in x]


def measure():
    log=history();n=len(log)+1;require(201<=n<=250 and len(DEV)==12,'segment cap')
    out=WORK/str(n);out.mkdir();exe=out/'dispatch'
    import shutil
    shutil.copy2(ROOT/'target/release/dispatch',exe)
    (out/'source').write_text(sha(ROOT/'src/dynamic.rs'))
    prev=[x for x in log[200:] if x['status']=='keep']
    def panel(label,program,mode):
        results=[]
        with (out/(label+'.jsonl')).open('x') as f:
            for row in DEV:
                for seed in row['policy_seeds']:
                    t=play(row,seed,program,mode);results.append(t);print(json.dumps(t,separators=(',',':')),file=f,flush=True)
                    print(label,row['id'],seed,t['stats'],flush=True)
        return score(results,DEV)
    stats=panel('primary',exe,'policy');veto=[]
    if not prev:
        reference=panel('replan',exe,'replan');print('replan',reference)
        (out/'replan.json').write_text(json.dumps(reference))
        require(0<stats['rejected']<stats['requests_offered'] and stats['completed']>0,'no admission challenge')
    elif stats['dispatch_score']<min(x['metric'] for x in prev):
        inc=min(prev,key=lambda x:x['metric']);old=WORK/str(inc['run'])/'dispatch'
        arms=[[],[]]
        for i,row in enumerate(DEV):
            for j,seed in enumerate(row['policy_seeds']):
                for idx in ((0,1) if (i+j)%2 else (1,0)):
                    arms[idx].append(play(row,seed,[old,exe][idx]))
        (out/'paired.json').write_text(json.dumps(arms,separators=(',',':')))
        a,b=[score(x,DEV) for x in arms]
        stats['paired_rejection_gain']=a['rejected']-b['rejected']
        stats['paired_score_gain']=a['dispatch_score']-b['dispatch_score']
        if stats['paired_score_gain']<=1e-13:veto.append('unconfirmed improvement')
    (WORK/'veto').write_text(', '.join(veto));(out/'metrics.json').write_text(json.dumps(stats))
    for k,v in stats.items():print(f'METRIC {k}={v:.15f}')

if __name__=='__main__':measure()
