"""Frozen measurement and qualification rules. No external services."""
import copy
import json
import math
import os
import select
import shutil
import statistics as st
import subprocess as sp
import struct
from oracle import Account
from scenarios import ROOT, WORK, PROFILES, table, materialize, require, sha, LOW, FLOORS
from run import encode, history

DOC=json.loads((ROOT/'wave6b.json').read_text())
DEV=[r for r in DOC['episodes'] if r['split']=='dev']
for name,h in DOC['protocol'].items():require(sha(ROOT/name)==h,'protocol drift '+name)
require(DOC['budget_ms']==100 and DOC['low_margin_max']==LOW and DOC['profile_min']==FLOORS,'contract drift')
CONTROLS=['road','myopic']


def payload(ac,seed):
    s=ac.state;rates=ac.rates
    fields=[rates[k] for k in ('km','hour','sunk_until','churn','cutoff')]+[ac.slots]
    for v in sorted(s.new):
        j=s.jobs[v];q=j['quote'] or {}
        fields.extend([j['margin'],j['penalty'],int(j['mandatory']),int(j['eligible'])])
        fields.extend(q.get(k,0) for k in ('fee','valid_until','pickup','start','capacity'))
    ids=[s.jobs[i]['vertex'] for i in range(len(s.jobs))]
    pack=struct.Struct('<'+str(len(ids))+'I').pack
    return encode(s,seed).rstrip()+b' '+(' '.join(map(str,fields))+'\n').encode()+b''.join(
        pack(*(s.table[unit][a][b] for b in ids)) for unit in ('ms','mm') for a in ids)


def decide(binary,mode,data):
    with sp.Popen([binary,mode],cwd=WORK,env={},stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0) as p:
        try:
            require(p.stdin.write(data)==len(data),'short write');p.stdin.close();p.stdin=None
            require(select.select([p.stdout],[],[],3)[0] and p.stdout.readline()==b'READY\n','startup')
            raw,_=p.communicate(timeout=.15)
        except BaseException:
            p.kill();p.wait();raise
    require(p.returncode==0,'solver failed')
    clock,*lines,end=raw.decode().splitlines();ns=int(clock)
    require(end=='END' and 0<ns<100_000_000,'late or incomplete '+clock)
    result=dict(ms=ns/1e6,plan=[])
    for name in ('internal','external','declined'):
        marker,*ids=lines.pop(0).split();require(marker==name[0].upper(),'action header')
        result[name]=list(map(int,ids))
    for i,line in enumerate(lines):
        idx,n,*nums=map(int,line.split());require(idx==i and n>0,'driver')
        trips=[];cur=0
        for _ in range(n):
            size=nums[cur];cur+=1;require(size>=0,'size');trips.append(nums[cur:cur+size]);cur+=size
        require(cur==len(nums),'malformed route');result['plan'].append(trips)
    return result


def play(row,seed,binary=None,mode=None,record=None,example=False):
    obj=materialize(row);ac=Account(obj,table(row['area']));decisions=[]
    if record is not None:require(len(record)==len(obj['events']),'incomplete episode')
    for i,b in enumerate(obj['events']):
        ac.reveal(b)
        step=decide(binary,mode,payload(ac,seed+i*104729)) if record is None else record[i]
        require(0<step['ms']<100,'deadline missed')
        changed=ac.apply(copy.deepcopy(step['plan']),step['internal'],step['external'],step['declined'])
        if record is not None:require(changed==step['changed'],'churn drift')
        decisions.append(dict(step,changed=changed))
    ledger=ac.finish()
    t=dict(day=row['id'],profile=row['profile'],seed=seed,decisions=decisions,ledger=ledger)
    if example:t.update(episode=obj,executed=ac.state.log)
    return t


def stats(results,rows):
    require([(t['day'],t['seed']) for t in results]==[(r['id'],s) for r in rows for s in r['policy_seeds']],'incomplete or reordered panel')
    days={r['id']:[] for r in rows};totals=[];timings=[]
    for t in results:
        record=t['ledger']['totals'];totals.append(record);days[t['day']].append(record['net'])
        timings.extend(b['ms'] for b in t['decisions'])
    require(len(timings)==9*len(results) and min(timings)>0 and max(timings)<100,'deadline')
    info={};profits=[]
    for profile in PROFILES:
        ids=[r['id'] for r in rows if r['profile']==profile]
        group=[t['ledger']['totals'] for t in results if t['day'] in ids]
        profit=st.mean(st.mean(days[i]) for i in ids)/100;profits.append(profit)
        info[profile+'_usd']=profit
        info[profile+'_service']=sum(x['completed'] for x in group)/sum(x['offered'] for x in group)
    def total(k):return sum(t[k] for t in totals)
    info.update(low_service=total('low_completed')/total('low'),internal_completed=total('internal'),external_completed=total('external'),
                rejections=total('rejected'),canceled=total('canceled'),fees_usd=total('fee')/100,paid_hours=total('paid_ms')/3600000,
                km=total('mm')/1e6,churn=total('changes'),p95_ms=sorted(timings)[math.ceil(.95*len(timings))-1],max_ms=max(timings),deadline_misses=0,
                contribution_per_day=st.mean(profits))
    return info


def guards(info,control=None):
    bars={**FLOORS,'low':DOC['low_min']};veto=[]
    for k,floor in bars.items():
        name=k+'_service'
        if control is not None:floor=max(floor,control[name]-DOC['relative_floor_pp']/100)
        if info[name]+1e-12<floor:veto.append(f'{name} {info[name]:.4f} < {floor:.4f}')
    return veto


def read(p):return [json.loads(x) for x in p.read_text().splitlines()]


def measure():
    log=history();n=len(log)+1
    require(301<=n<=350 and json.load(open(ROOT/'.auto/config.json'))['maxIterations']==50,'cap')
    out=WORK/str(n);out.mkdir();binary=out/'economic_dispatch';shutil.copy2(WORK/'release/economic_dispatch',binary)
    (out/'source').write_text(sha(ROOT/'src/economics/search.rs'))
    prev=[x for x in log[300:] if x['status']=='keep']
    def panel(method):
        trials=[]
        with (out/(method+'.jsonl')).open('x') as f:
            for row in DEV:
                for seed in row['policy_seeds']:
                    t=play(row,seed,binary,method);trials.append(t);print(json.dumps(t,separators=(',',':')),file=f,flush=True)
        return stats(trials,DEV)
    if not prev:
        refs={k:panel(k) for k in CONTROLS}
        eligible=[k for k in CONTROLS if not guards(refs[k])]
        print('qualification',[(k,guards(refs[k]),refs[k]['contribution_per_day']) for k in CONTROLS])
        require(eligible,'no qualifying control')
        mode=max(eligible,key=lambda k:refs[k]['contribution_per_day'])
        control=dict(mode=mode,refs=refs);(out/'controls.json').write_text(json.dumps(control,indent=2))
        info=refs[mode].copy()
    else:
        control=json.loads((WORK/str(prev[0]['run'])/'controls.json').read_text());refs=control['refs'];mode='candidate';info=panel(mode)
    (out/'mode').write_text(mode)
    best=refs[control['mode']];veto=guards(info,best)
    for k in CONTROLS:info['lift_'+k]=info['contribution_per_day']-refs[k]['contribution_per_day']
    if prev and info['contribution_per_day']>prev[-1]['metric']+1e-9:
        old=WORK/str(prev[-1]['run']);arms=[[],[]]
        for i,row in enumerate(DEV):
            for j,seed in enumerate(row['policy_seeds']):
                for idx in ((0,1) if (i+j)%2 else (1,0)):
                    arm=[old,out][idx];arms[idx].append(play(row,seed,arm/'economic_dispatch',(arm/'mode').read_text()))
        (out/'paired.json').write_text(json.dumps(arms,separators=(',',':')))
        a,b=[stats(v,DEV) for v in arms];veto+=guards(b,best)
        info['paired_gain']=b['contribution_per_day']-a['contribution_per_day']
        if info['paired_gain']<=1e-9:veto.append('unconfirmed paired gain')
        for k in ('vehicle','labor','fee','disruption'):
            diff=st.mean(y['ledger']['totals'][k]-x['ledger']['totals'][k] for x,y in zip(*arms))/100
            info['stress_'+k]=info['paired_gain']-.2*abs(diff)
    (WORK/'veto').write_text('; '.join(veto));(out/'metrics.json').write_text(json.dumps(info,indent=2))
    for k,v in info.items():print(f'METRIC {k}={v:.12f}')

if __name__=='__main__':measure()
