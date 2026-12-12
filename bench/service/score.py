"""Matched service gates, integer-cent counterfactuals, and recorded-action replay."""
import copy
import json
import statistics as st
from design import (ROOT, WORK, PROFILES, LOW, FLOORS, MANIFEST, VIEWS, HYBRIDS,
                    table, require, sha, materialize)
import panel as transport
import sys
# Legacy imports prepend their own directories, including road/measure.py.
sys.path.insert(0, str(ROOT/'bench/service'))
from oracle import Account

# Reuse the exact Wave 6B watchdog and released-road serialization. The only
# transport change is four counts computed from this policy's own past actions.
transport.WORK = WORK
DOC = json.loads(MANIFEST.read_text())
for name,h in DOC['protocol'].items():
    require(sha(ROOT/name)==h, 'frozen file changed: '+name)
require(DOC['budget_ms']==100 and DOC['profile_min']==FLOORS and DOC['low_margin_max']==LOW
        and DOC['relative_floor_pp']==1 and DOC['low_min']==0.6 and list(VIEWS)==DOC['views']
        and list(HYBRIDS)==DOC['hybrids'], 'protocol drift')
DEV = [r for r in DOC['episodes'] if r['split']=='dev']


def payload(ac,seed,recent=()):
    head,body = transport.payload(ac,seed).split(b'\n',1)
    counts = [sum(x[i] for x in recent[-2:]) for i in range(4)]
    return head + (' '+' '.join(map(str,counts))+'\n').encode() + body


def play(row,seed,binary=None,mode=None,record=None,example=False):
    obj = materialize(row)
    ac = Account(obj,table(row['area']))
    decisions, recent = [], []
    if record is not None:require(len(record)==len(obj['events']),'missing batch')
    for i,b in enumerate(obj['events']):
        ac.reveal(b)
        step = (transport.decide(binary,mode,payload(ac,seed+i*DOC['policy_stride'],recent))
                if record is None else record[i])
        require(0<step['ms']<100,'deadline')
        changed = ac.apply(copy.deepcopy(step['plan']),step['internal'],step['external'],step['declined'])
        if record is not None:require(changed==step['changed'],'churn mismatch')
        decisions.append(dict(step,changed=changed))
        low = {j['id'] for j in b['arrivals'] if j['margin']<=LOW}
        recent.append((len(b['arrivals']),len(step['declined']),len(low),len(low.intersection(step['declined']))))
    ledger = ac.finish()
    totals = ledger['totals']
    requested = {v for b in obj['events'] for v in b['cancel']}
    jobs = [j for j in ledger['jobs'] if j['action']!='initial']
    must = [j for j in jobs if ac.state.jobs[j['id']]['mandatory']]
    totals.update(mandatory_canceled=sum(j['cancel'] is not None for j in must),
                  mandatory_done=sum(j['done'] for j in must), mandatory_requested=sum(j['id'] in requested for j in must),
                  uncanceled_offered=len(jobs)-len(requested),
                  uncanceled_done=sum(j['done'] and j['id'] not in requested for j in jobs),
                  truck_ms=sum(t['last_return_ms'] for t in ledger['trucks']))
    require(totals['mandatory_done']+totals['mandatory_canceled']==totals['mandatory'],'mandatory loss')
    if row['split']=='stress':require(totals['mandatory']==len(jobs) and not totals['rejected'],'stress')
    for label,lo,hi in [('low',0,LOW),('mid',LOW+1,2500),('high',2501,10**9)]:
        band = [j for j in jobs if lo<=ac.state.jobs[j['id']]['margin']<=hi]
        totals[label+'_offered'] = len(band)
        totals[label+'_done'] = sum(j['done'] for j in band)
        totals[label+'_declines'] = sum(j['action']=='decline' for j in band)
    result = dict(day=row['id'],profile=row['profile'],seed=seed,decisions=decisions,ledger=ledger)
    if example:result.update(episode=obj,executed=ac.state.log)
    return result


def cents(x):
    simple = x['earned']-x['fee']-x['vehicle']-x['penalty']
    values = (simple-x['labor']-x['disruption'], simple-x['labor'], simple-x['disruption'], simple)
    require(values[0]==x['net'] and all(type(v) is int for v in values),'cash mismatch')
    return values


def stats(panel,rows):
    info = transport.stats(panel,rows)
    totals = [t['ledger']['totals'] for t in panel]
    def total(key):return sum(x[key] for x in totals)
    info.update(completed=total('completed'),offered=total('offered'),service=total('completed')/total('offered'),
                excluding_requests=total('uncanceled_done')/total('uncanceled_offered'),
                truck_hours=total('truck_ms')/3600000,failures=0)
    for key in ('mandatory','mandatory_requested','mandatory_canceled','mandatory_done'):
        info[key]=total(key)
    for label in ('low','mid','high'):
        for suffix in ('_offered','_done','_declines'):info[label+suffix]=total(label+suffix)
    return info


def flags(info,ref):
    errors = []
    if info['completed']<ref['completed']:errors.append(f"completed {info['completed']} < {ref['completed']}")
    for p,floor in dict(FLOORS,low=DOC['low_min']).items():
        key = p+'_service'
        limit = max(floor,ref[key]-DOC['relative_floor_pp']/100)
        if info[key]+1e-12<limit:errors.append(f'{key} {info[key]:.6f} < {limit:.6f}')
    return errors


def paired(panel,road,rows):
    info,ref = stats(panel,rows),stats(road,rows)
    days=[];start=0
    for r in rows:
        n=len(r['policy_seeds']);end=start+n
        pairs=[(x['ledger']['totals'],y['ledger']['totals']) for x,y in zip(panel[start:end],road[start:end])]
        delta=[tuple(a-b for a,b in zip(cents(x),cents(y))) for x,y in pairs]
        days.append(dict(day=r['id'],profile=r['profile'],lifts=[sum(col)/(n*100) for col in zip(*delta)],
                         completed=st.mean(x['completed']-y['completed'] for x,y in pairs),
                         low=st.mean(x['low_completed']-y['low_completed'] for x,y in pairs)))
        start=end
    for i,v in enumerate(VIEWS):
        info[v]=st.mean(st.mean(d['lifts'][i] for d in days if d['profile']==p) for p in PROFILES)
    info['robust_lift_usd_day']=min(info[v] for v in VIEWS)
    info['regressed_days']=sum(d['completed']<0 for d in days)
    return dict(metrics=info,flags=flags(info,ref),days=days)
