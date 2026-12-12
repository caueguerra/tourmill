"""One-shot dynamic comparison and offline audit. Never launches another experiment."""
import fcntl
import random
import sys
import json
import os
import subprocess as sp
import statistics as st
from run import play, score, history, ROOT, DOC, DEV, WORK, sha, require
from schema import check

OUT=ROOT/'report/wave5'
ROWS=[r for r in DOC['episodes'] if r['split']=='holdout']
METHODS=['insertion','replan','champion']


def read(path):return [json.loads(line) for line in path.read_text().splitlines()]


def write(f,v):
    print(json.dumps(v,separators=(',',':')),file=f,flush=True);os.fsync(f.fileno())


def order():
    for i,r in enumerate(ROWS):
        for j,seed in enumerate(r['policy_seeds']):
            k=(i+j)%3
            for method in METHODS[k:]+METHODS[:k]:yield (r['id'],seed,method)


def evidence():
    issued=[tuple(t) for t in read(OUT/'issued.jsonl')];raw=read(OUT/'raw.jsonl')
    require(issued==list(order())[:len(issued)] and len(set(issued))==len(issued),'bad journal')
    keys=[(r['day'],r['seed'],r['method']) for r in raw]
    require(len(set(keys))==len(keys) and set(keys)<=set(issued),'duplicate or orphan')
    return issued,dict(zip(keys,raw))


def ci(xs):
    rng=random.Random(257);n=len(xs)
    boot=sorted(sum(rng.choices(xs,k=n))/n for _ in range(10000))
    return [boot[249],boot[9749]]


def report():
    meta=json.loads((OUT/'meta.json').read_text())
    for f,h in meta['protocol'].items():require(sha(ROOT/f)==h,'changed '+f)
    issued,raw=evidence();errors=[];panels={m:[] for m in METHODS}
    rows={r['id']:r for r in ROWS}
    for key in order():
        name,seed,method=key;t=raw.get(key)
        if t is None or 'error' in t:
            errors.append([*key, t['error'] if t else ('missing' if key in issued else 'unissued')]);continue
        audited=play(rows[name],seed,record=t['decisions'])
        require(audited['stats']==t['stats'],'mismatched score');panels[method].append(audited)
    out=dict(errors=errors,methods={},comparisons={})
    for name,results in panels.items():
        info=dict(valid_days=len(results),expected_days=len(ROWS)*3)
        if len(results)==len(ROWS)*3:
            info.update(score(results,ROWS));info['acceptance_pct']=100*info['accepted']/info['requests_offered']
        out['methods'][name]=info
    for method in METHODS[:2]:
        if any('dispatch_score' not in out['methods'][m] for m in (method,'champion')):continue
        pairs=list(zip(panels[method],panels['champion']))
        wins=[];days=[]
        for i,row in enumerate(ROWS):
            block=pairs[i*3:i*3+3];wtl=[]
            for a,b in block:
                key=lambda t:tuple(t['stats'][k] for k in ('rejected','disrupted_stops','distance'))
                wtl.append(1 if key(a)>key(b) else -1 if key(a)<key(b) else 0)
            wins.extend(wtl)
            change={k:st.mean(b['stats'][k]-a['stats'][k] for a,b in block) for k in ('accepted','completed','disrupted_stops','distance','active_vehicles')}
            days.append(dict(day=row['id'],wtl=[wtl.count(v) for v in (1,0,-1)],changes=change))
        effects={}
        for k in days[0]['changes']:
            xs=[r['changes'][k] for r in days];effects[k]=dict(mean=st.mean(xs),ci95=ci(xs))
        out['comparisons'][method]=dict(pairs=[wins.count(v) for v in (1,0,-1)],effects=effects,days=days)
    (OUT/'summary.json').write_text(json.dumps(out,indent=2)+'\n')
    lines=['# Dynamic dispatch · Wave 5','', '24 fresh simulated days × three policy seeds. No missing or invalid episode is scored. No method-level score for incomplete panels.','',
           '| Policy | Valid | Offered | Accepted | Rejected | Delivered | Canceled after admission | Churn | Truck-days | Distance | p50 / p95 / max ms |','|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for k,v in out['methods'].items():
        fields=' | '.join(str(v.get(x,'—')) for x in ['requests_offered','accepted','rejected','completed','canceled_after_accept','disrupted_stops','active_vehicles'])
        timing=' / '.join(f'{v[x]:.3f}' for x in ('p50_ms','p95_ms','max_ms')) if 'distance' in v else '—'
        lines.append(f"| {k} | {v['valid_days']}/72 | {fields} | {round(v['distance'],2) if 'distance' in v else '—'} | {timing} |")
    lines+=['',f'{len(errors)} failures or missing episodes. [Summary, per-day comparisons and errors](summary.json) · [Raw decisions](raw.jsonl) · [Journal](issued.jsonl) · [Development replay](../../replay/README.md).',
            '', 'Paired effects per day (champion minus control); 95% percentile intervals resample 24 independent days keeping all three policy seeds together, 10,000 draws. Wins compare rejections, then churn, then distance. Deliveries below refer only to dynamic offers.']
    for name,c in out['comparisons'].items():
        lines+=['',f"## Versus {name} · W/T/L {c['pairs']}",'']
        for k,v in c['effects'].items():
            a,b=v['ci95'];lines.append(f"- {k}: {v['mean']:+.3f} [{a:+.3f}, {b:+.3f}]")
    lines+=['','Offline: `python3 bench/dynamic/final.py audit` replays archived decisions only. Never rerun an issued key. See [protocol](../../.auto/prompt.md).']
    (OUT/'README.md').write_text('\n'.join(lines)+'\n')
    print(out['methods'],errors)


def main():
    mode=sys.argv[1] if len(sys.argv)>1 else 'start'
    require(mode in ('audit','start','--continue-unissued'),'mode')
    require(len(ROWS)==24 and len(set(order()))==216,'split')
    if mode=='start':OUT.mkdir()
    lock=(OUT/'lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    if mode=='audit':report();return
    log=history();require([t['run'] for t in log]==list(range(1,251)),'cap')
    keeps=[x for x in log[200:] if x['status']=='keep'];base=keeps[0]['run']
    # Native keep_on_tie can replace the implementation at an identical score.
    # Freeze that last accepted revision, never the first occurrence of a tie.
    winner=keeps[-1]['run']
    require(keeps[-1]['metric']==min(x['metric'] for x in keeps),'last keep is not best')
    programs={k:WORK/str(winner if k=='champion' else base)/'dispatch' for k in METHODS}
    require((WORK/str(winner)/'source').read_text()==sha(ROOT/'src/dynamic.rs'),'solver drift')
    require(not sp.check_output(['git','status','--porcelain','--','src','Cargo.toml','Cargo.lock']),'dirty solver')
    tag='tourmill-wave5-champion'
    if mode=='start':sp.run(['git','tag',tag,'HEAD'],check=True)
    import hashlib
    tags={}
    for t,n in [(tag,winner),('tourmill-wave5-baseline',base)]:
        tags[t]=sp.check_output(['git','rev-parse',t],text=True).strip()
        require(hashlib.sha256(sp.check_output(['git','show',t+':src/dynamic.rs'])).hexdigest()==(WORK/str(n)/'source').read_text(),'tag drift')
    files=['wave5.json','src/dynamic.rs','src/bin/dispatch.rs','Cargo.lock','Cargo.toml']+['bench/dynamic/'+x+'.py' for x in ('generate','sim','run','final','schema')]
    meta=dict(baseline=base,winner=winner,tags=tags,binaries={k:sha(p) for k,p in programs.items()},protocol={f:sha(ROOT/f) for f in files})
    if mode=='start':
        with (OUT/'meta.json').open('x') as f:write(f,meta)
        (OUT/'issued.jsonl').touch(exist_ok=False);(OUT/'raw.jsonl').touch(exist_ok=False)
        name,seed=DOC['example'];row=next(r for r in DEV if r['id']==name)
        chosen=next(t for t in read(WORK/str(winner)/'primary.jsonl') if t['day']==name and t['seed']==seed)
        fixture=play(row,seed,record=chosen['decisions'],trace=True);check(fixture)
        with (ROOT/'replay/dispatch-v1.json').open('x') as f:write(f,fixture)
    else:require(json.loads((OUT/'meta.json').read_text())==meta,'recovery drift')
    issued,_=evidence();rows={r['id']:r for r in ROWS}
    with (OUT/'issued.jsonl').open('a') as journal,(OUT/'raw.jsonl').open('a') as raw:
        for name,seed,method in list(order())[len(issued):]:
            write(journal,[name,seed,method])
            try:t=play(rows[name],seed,programs[method],'replan' if method=='replan' else 'policy')
            except Exception as ex:t=dict(day=name,seed=seed,error=repr(ex))
            write(raw,dict(method=method,**t));print(name,seed,method,t.get('error','verified'))
    report();print('REPORT COMPLETE')

if __name__=='__main__':main()
