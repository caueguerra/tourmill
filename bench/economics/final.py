"""Frozen comparison and solver-free audit of the Wave 6B evidence."""
import fcntl
import hashlib
import random
import sys
from panel import (ROOT, WORK, DOC, DEV, PROFILES, CONTROLS, history, read, play,
                   stats, guards, require, sha, json, os, sp, st)

OUT=ROOT/'report/wave6b'
ROWS=[r for r in DOC['episodes'] if r['split']=='sealed']
METHODS=CONTROLS+['champion']


def order():
    for i,r in enumerate(ROWS):
        for j,seed in enumerate(r['policy_seeds']):
            shift=(i+j)%3
            for m in METHODS[shift:]+METHODS[:shift]:yield r['id'],seed,m


def durable(f,x):
    print(json.dumps(x,separators=(',',':')),file=f,flush=True);os.fsync(f.fileno())


def evidence():
    issued=[tuple(x) for x in read(OUT/'issued.jsonl')];raw=read(OUT/'raw.jsonl')
    keys=[(x['day'],x['seed'],x['method']) for x in raw]
    require(issued==list(order())[:len(issued)] and len(set(issued))==len(issued),'issuance drift')
    require(len(set(keys))==len(keys) and set(keys)<=set(issued),'invalid results')
    return issued,dict(zip(keys,raw))


def ci(values):
    rng=random.Random(6911);n=len(values)
    samples=sorted(sum(rng.choices(values,k=n))/n for _ in range(10000))
    return [samples[249],samples[9749]]


def compare(control,champion):
    pairs=list(zip(control,champion));days=[]
    for i in range(0,len(pairs),3):
        group=pairs[i:i+3];diff={}
        for k in ('net','earned','vehicle','labor','fee','penalty','disruption','completed','low_completed','internal','external','canceled','rejected','changes','mm','paid_ms'):
            diff[k]=st.mean(b['ledger']['totals'][k]-a['ledger']['totals'][k] for a,b in group)
        days.append(dict(day=group[0][0]['day'],profile=group[0][0]['profile'],delta=diff))
    def effect(k):
        v=[d['delta'][k]/100 for d in days];return dict(usd=st.mean(v),ci95=ci(v))
    sensitivity={}
    for k in ('vehicle','labor','fee','penalty','disruption','earned'):
        sign=1 if k=='earned' else -1
        sensitivity[k]=[st.mean((d['delta']['net']+sign*scale*d['delta'][k])/100 for d in days) for scale in (-0.2,0.2)]
    lifts=[d['delta']['net'] for d in days]
    return dict(lift=effect('net'),win_tie_loss=[sum(v>0 for v in lifts),lifts.count(0),sum(v<0 for v in lifts)],
                service_delta=st.mean(d['delta']['completed'] for d in days),sensitivity=sensitivity,days=days)


def audit():
    meta=json.loads((OUT/'meta.json').read_text());issued,raw=evidence()
    for path,h in meta['hashes'].items():require(sha(ROOT/path)==h,'hash drift '+path)
    by_id={r['id']:r for r in ROWS};errors=[];panels={m:[] for m in METHODS}
    for key in order():
        name,seed,method=key;t=raw.get(key)
        if not t or 'error' in t:
            errors.append([*key,t['error'] if t else ('missing' if key in issued else 'unissued')]);continue
        replay=play(by_id[name],seed,record=t['decisions'])
        require(replay['ledger']==t['ledger'] and t['profile']==replay['profile'],'ledger mismatch')
        panels[method].append(replay)
    example=read(OUT/'example.json')[0];name,seed=DOC['example']
    require(example==play(next(r for r in DEV if r['id']==name),seed,record=example['decisions'],example=True),'example drift')
    summary=dict(errors=errors,panels={},profiles={},paired={})
    lines=['# Wave 6B · economic dispatch','', 'Synthetic USD, not observed profits or customer savings. Fresh demand and rate combinations on reused OSM geographies. [Contract](../../bench/economics/README.md) · [Manifest](../../wave6b.json) · [Decisions and ledgers](raw.jsonl) · [Development example](example.json).',
           '',f'{len(errors)} invalid or missing trials. No aggregate score for incomplete methods. Day-weighted average USD contribution. All other totals across 72 episodes.','',
           '| Policy | USD/day | Internal | External | Declined | Canceled | Fees USD | Paid h | km | Changes | p95 / max ms |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for m,panel in panels.items():
        if len(panel)!=72:summary['panels'][m]=dict(valid=len(panel));continue
        x=stats(panel,ROWS);summary['panels'][m]=x
        lines.append(f"| {m} | {x['contribution_per_day']:.2f} | {x['internal_completed']} | {x['external_completed']} | {x['rejections']} | {x['canceled']} | {x['fees_usd']:.2f} | {x['paid_hours']:.2f} | {x['km']:.2f} | {x['churn']} | {x['p95_ms']:.3f} / {x['max_ms']:.3f} |")
    for profile in PROFILES:
        group={};summary['profiles'][profile]=group
        for m,panel in panels.items():
            subset=[t for t in panel if t['profile']==profile]
            if len(subset)!=24:continue
            xs=[r['ledger']['totals'] for r in subset];tot={k:sum(t[k] for t in xs) for k in xs[0]}
            group[m]=dict(totals=tot,usd=tot['net']/2400,service=tot['completed']/tot['offered'],low=tot['low_completed']/tot['low'],negative_days=sum(t['net']<0 for t in xs))
    lines+=['','| Profile | Method | USD/day | Fulfilled | Low margin | Negative episodes |','|---|---|---:|---:|---:|---:|']
    for profile,group in summary['profiles'].items():
        for m,t in group.items():lines.append(f"| {profile} | {m} | {t['usd']:.2f} | {t['service']:.2%} | {t['low']:.2%} | {t['negative_days']} |")
    lines+=['','## Paired effects','', 'Champion minus comparator. Bootstrap resamples 24 day means (all seeds together), 10,000 draws. Win/tie/loss by day. Stress figures are fixed-decision rescoring, not new pricing or behavioral trials.']
    for m in CONTROLS:
        if len(panels[m])!=72 or len(panels['champion'])!=72:continue
        comp=compare(panels[m],panels['champion']);summary['paired'][m]=comp
        comp['profiles']={k:compare(*[[x for x in panels[arm] if x['profile']==k] for arm in (m,'champion')]) for k in PROFILES}
        for k,c in [('overall',comp),*comp['profiles'].items()]:
            v=c['lift'];lo,hi=v['ci95'];lines.append(f"\n- {m}, {k}: {v['usd']:+.2f} USD/day [{lo:+.2f}, {hi:+.2f}], W/T/L {c['win_tie_loss']}, completed/day {c['service_delta']:+.2f}")
        lines+=['',f'Contribution lift vs {m} under −20% / +20% line-item error (USD/day):']
        for k,(a,b) in comp['sensitivity'].items():lines.append(f'- {k}: {a:+.2f} / {b:+.2f}')
    if not errors:
        summary['service_flags']=guards(summary['panels']['champion'],summary['panels'][meta['baseline_mode']])
        lines+=['','Service flags versus the preselected control on this panel: '+str(summary['service_flags'])]
    lines+=['','Offline audit: `python3 bench/economics/final.py audit` (no solver calls). [Full summary](summary.json) · [Journal](issued.jsonl) · [Metadata](meta.json). No reruns of issued keys.', '', 'Road data © OpenStreetMap contributors via Geofabrik, [ODbL 1.0](https://www.openstreetmap.org/copyright).']
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');(OUT/'README.md').write_text('\n'.join(lines)+'\n')
    print('audit',len(issued),errors)


def main():
    mode=sys.argv[1] if len(sys.argv)>1 else 'start';require(mode in ('start','audit','--continue-unissued'),'mode')
    require(len(set(order()))==216 and len(ROWS)==24 and not {r['id'] for r in DEV}&{r['id'] for r in ROWS},'split')
    if mode=='start':OUT.mkdir(parents=True)
    lock=(OUT/'lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if mode=='audit':audit();return
    log=history();require([e['run'] for e in log]==list(range(1,351)),'wrong cap')
    keeps=[e for e in log[300:] if e['status']=='keep'];base=keeps[0]['run'];winner=keeps[-1]['run']
    require(keeps[-1]['metric']==max(x['metric'] for x in keeps),'not selected source')
    chosen=WORK/str(winner);selector=(chosen/'mode').read_text()
    require(sha(ROOT/'src/economics/search.rs')==(chosen/'source').read_text(),'solver drift')
    require(not sp.check_output(['git','status','--porcelain','--','src/economics','bench/economics','wave6b.json']),'dirty protocol')
    tag='tourmill-wave6b-champion'
    if mode=='start':sp.run(['git','tag',tag,'HEAD'],check=True)
    binaries={k:WORK/str(winner if k=='champion' else base)/'economic_dispatch' for k in METHODS}
    files=['wave6b.json','src/economics/Cargo.toml','src/economics/Cargo.lock','src/economics/search.rs','bench/economics/final.py','bench/economics/checks.py',*DOC['protocol']]
    files+=['bench/road/data/'+k+'.json' for k in DOC['roads']]
    meta=dict(baseline=base,winner=winner,baseline_mode=(WORK/str(base)/'mode').read_text(),selector=selector,
              tag=sp.check_output(['git','rev-parse',tag],text=True).strip(),hashes={k:sha(ROOT/k) for k in files},binaries={k:sha(p) for k,p in binaries.items()})
    if mode=='start':
        with (OUT/'meta.json').open('x') as f:durable(f,meta)
        for name in ('issued','raw'):(OUT/(name+'.jsonl')).touch(exist_ok=False)
    else:require(json.loads((OUT/'meta.json').read_text())==meta,'recovery hash mismatch')
    issued,_=evidence()
    if not (OUT/'example.json').exists():
        name,seed=DOC['example'];entry=next(t for t in read(chosen/(selector+'.jsonl')) if t['day']==name and t['seed']==seed)
        example=play(next(r for r in DEV if r['id']==name),seed,record=entry['decisions'],example=True)
        with (OUT/'example.json').open('x') as f:durable(f,example)
    rows={r['id']:r for r in ROWS}
    with (OUT/'issued.jsonl').open('a') as gate,(OUT/'raw.jsonl').open('a') as output:
        for ident,seed,method in list(order())[len(issued):]:
            durable(gate,[ident,seed,method])
            try:t=play(rows[ident],seed,binaries[method],selector if method=='champion' else method)
            except Exception as e:t=dict(day=ident,seed=seed,error=repr(e))
            durable(output,dict(t,method=method));print(ident,seed,method,t.get('error','verified'))
    audit();print('REPORT COMPLETE')

if __name__=='__main__':main()
