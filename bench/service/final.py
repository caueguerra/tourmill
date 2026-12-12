"""Wave 6C one-shot evaluator. Audit never starts a dispatch process."""
import fcntl
import json
import os
import random
import statistics as st
import subprocess as sp
import sys
from pathlib import Path
from score import DOC, ROOT, WORK, DEV, PROFILES, VIEWS, play, paired, stats, require, sha
from measure import segment, load, save, reference, POLICY, METRIC

OUT=ROOT/'report/wave6c'
PANELS={s:[r for r in DOC['episodes'] if r['split']==s] for s in ('sealed','stress')}
TAG='tourmill-wave6c-champion'


def methods(split):
    return ['road','economic','myopic','hybrid','winner']+(['outsource'] if split=='stress' else [])


def order():
    for split,rows in PANELS.items():
        names=methods(split)
        for i,r in enumerate(rows):
            for j,s in enumerate(r['policy_seeds']):
                k=(i+j)%len(names)
                for m in names[k:]+names[:k]:yield r['id'],s,m


def durable(f,obj):
    f.write(json.dumps(obj,separators=(',',':'))+'\n');f.flush();os.fsync(f.fileno())


def journal():
    issued=[tuple(json.loads(l)) for l in (OUT/'issued.jsonl').read_text().splitlines()]
    raw={}
    for line in (OUT/'raw.jsonl').read_text().splitlines():
        x=json.loads(line);key=(x['day'],x['seed'],x['method'])
        require(key not in raw,'duplicate result');raw[key]=x
    require(issued==list(order())[:len(issued)] and len(set(issued))==len(issued) and set(raw)<=set(issued),'issuance drift')
    return issued,raw


def effects(days):
    groups=[[d for d in days if d['profile']==p] for p in PROFILES]
    groups=[g for g in groups if g]
    # Reuse each stratified draw across all four worlds. Day vectors already
    # average matched policy seeds; neither seeds nor individual jobs are iid.
    def views(groups):
        return [sum(sum(d['lifts'][i] for d in g)/len(g) for g in groups)/len(groups) for i in range(4)]
    point=views(groups);rng=random.Random(DOC['bootstrap_seed'])
    draws=sorted(min(views([rng.choices(g,k=len(g)) for g in groups])) for _ in range(DOC['draws']))
    return dict(views=dict(zip(VIEWS,point)),robust=min(point),ci95=[draws[249],draws[9749]],
                nominal_losses=sum(d['lifts'][0]<0 for d in days),
                losses_by_view={v:sum(d['lifts'][i]<0 for d in days) for i,v in enumerate(VIEWS)},
                completion_losses=sum(d['completed']<0 for d in days),low_losses=sum(d['low']<0 for d in days),
                completed_per_day=st.mean(d['completed'] for d in days))


def plot(group):
    points={k:(x['effect']['completed_per_day'],x['effect']['robust']) for k,x in group.items()}
    dx=max([1]+[abs(x) for x,y in points.values()]);dy=max([1]+[abs(y) for x,y in points.values()])
    svg=['<svg xmlns="http://www.w3.org/2000/svg" width="840" height="440" viewBox="0 0 840 440">',
         '<rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" font-size="14" fill="#182c42">',
         '<text x="28" y="24">Sealed • robust lift (USD/day) vs road</text>',
         '<path stroke="#94a3b8" d="M50 210H590 M320 40V380"/>',
         '<text x="140" y="424">Δ completed deliveries per day vs road</text>']
    for k in (-1,0,1):
        svg.append(f'<text x="{320+k*242}" y="401" text-anchor="middle">{dx*k:.2f}</text><text x="12" y="{210-k*150}">{dy*k:.1f}</text>')
    for i,(name,(x,y)) in enumerate(points.items()):
        color=['#465361','#b45309','#8b5cf6','#0284c7','#008564'][i]
        svg.append(f'<circle cx="{320+242*x/dx}" cy="{210-150*y/dy}" r="{10-i}" fill="{color}"/><text x="597" y="{88+45*i}" fill="{color}">{name}: {x:+.2f}, ${y:+.2f}</text>')
    (OUT/'tradeoff.svg').write_text('\n'.join(svg+['</g></svg>','']))


def report(summary):
    lines=['# Wave 6C · service qualification first','',summary['decision'],'',
           'Synthetic demand and prices on reused directed roads, not customer savings. [Protocol](../../bench/service/README.md) · [Manifest](../../wave6c.json) · [Evidence](raw.jsonl) · [Audit data](summary.json).',
           '',f"Frozen run #{summary['winner']}; {len(summary['errors'])} missing or invalid trials. All main gates are relative to matched road plus the absolute floors. No sealed tuning."]
    for split,group in summary['panels'].items():
        lines+=['','## '+('Sealed comparison' if split=='sealed' else 'Committed workload — separate diagnostic, all offers mandatory'),'',
                '|Method|Gate failures|Completed|Urgent|Dense|Expensive|Low|Excl. requests|Declines|Mandatory completed / canceled|',
                '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for m,a in group.items():
            x=a['metrics'];status='; '.join(a['flags']) or 'none'
            lines.append(f"|{m}|{status}|{x['completed']}|{x['urgent_service']:.2%}|{x['dense_service']:.2%}|{x['expensive_service']:.2%}|{x['low_service']:.2%}|{x['excluding_requests']:.2%}|{x['rejections']}|{x['mandatory_done']} / {x['mandatory_canceled']}|")
        lines+=['','|Method|Nominal|No churn|No OT|Neither|Robust [95% CI]|Δ completed/day|Days down: completed / nominal|',
                '|---|---:|---:|---:|---:|---:|---:|---:|']
        for m,a in group.items():
            e=a['effect'];lo,hi=e['ci95'];v='|'.join(f'{z:+.2f}' for z in e['views'].values())
            lines.append(f"|{m}|{v}|{e['robust']:+.2f} [{lo:+.2f}, {hi:+.2f}]|{e['completed_per_day']:+.2f}|{e['completion_losses']} / {e['nominal_losses']}|")
        if split=='sealed':lines+=['','![Fixed controls and winner](tradeoff.svg)']
        lines+=['','|Method|Low done/offered|Mid|High|Courier USD|Truck h / OT h|km|Changes|p95 / max ms|',
                '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
        for m,a in group.items():
            x=a['metrics'];bands='|'.join(f"{x[k+'_done']}/{x[k+'_offered']}" for k in ('low','mid','high'))
            lines.append(f"|{m}|{bands}|{x['fees_usd']:.2f}|{x['truck_hours']:.2f} / {x['paid_hours']:.2f}|{x['km']:.2f}|{x['churn']}|{x['p95_ms']:.3f} / {x['max_ms']:.3f}|")
        if 'winner' in group:
            lines+=['','### Frozen winner by profile (USD/day vs road)','']
            for p,e in group['winner']['profiles'].items():
                lo,hi=e['ci95']
                lines.append(f"- {p}: robust {e['robust']:+.2f} [{lo:+.2f}, {hi:+.2f}], nominal {e['views']['nominal']:+.2f}; completions/day {e['completed_per_day']:+.2f}, down on {e['completion_losses']} days.")
    lines+=['','Day-clustered percentile intervals: 10,000 draws within profiles, all seeds together; minimum recomputed after aggregation. Price views revalue the same decisions. Day-level regressions, margin-band declines and all control profile effects are in [summary.json](summary.json).',
            '', 'The [development example](example.json) contains the preselected day, decisions, executed vehicle events and reconciled ledgers. [Development controls](development.json) include failed qualifications. [Issued keys](issued.jsonl) · [Hashes](meta.json). Offline audit: `python3 bench/service/final.py audit`.',
            '', 'Road data © OpenStreetMap contributors via Geofabrik, [ODbL 1.0](https://www.openstreetmap.org/copyright).']
    (OUT/'README.md').write_text('\n'.join(lines)+'\n')
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')


def audit():
    meta=load(OUT/'meta.json');issued,raw=journal()
    for name,h in meta['hashes'].items():require(sha(ROOT/name)==h,'hash drift '+name)
    ex=load(OUT/'example.json');name,seed=DOC['example']
    require(ex==play(next(r for r in DEV if r['id']==name),seed,record=ex['decisions'],example=True),'example mismatch')
    errors=[];panels={}
    for split,rows in PANELS.items():
        group={};panels[split]=group;road=None
        for m in methods(split):
            panel=[]
            for r in rows:
                for s in r['policy_seeds']:
                    key=(r['id'],s,m);x=raw.get(key)
                    if x is None or 'error' in x:
                        errors.append([*key,x['error'] if x else ('missing' if key in issued else 'unissued')]);continue
                    t=play(r,s,record=x['decisions']);require(dict(t,method=m)==x,'ledger drift')
                    panel.append(t)
            if len(panel)!=sum(len(r['policy_seeds']) for r in rows):continue
            if m=='road':road=panel
            if road is None:continue
            a=paired(panel,road,rows);group[m]=a
            a['effect']=effects(a['days'])
            a['profiles']={p:effects([d for d in a['days'] if d['profile']==p]) for p in PROFILES}
            require(abs(a['effect']['robust']-a['metrics'][METRIC])<1e-8,'bootstrap statistic drift')
            if m=='road':require(a['metrics'][METRIC]==0,'identity')
    plot(panels['sealed'])
    reasons=['incomplete or invalid comparison'] if errors else []
    if not errors:
        main=panels['sealed']['winner']
        reasons.extend(main['flags'])
        if main['effect']['ci95'][0]<=0:reasons.append('robust lower 95% bound is not positive')
    decision='Keep road as the safe reference: '+'; '.join(reasons)+'.' if reasons else 'Promotion candidate: all sealed service gates passed and the robust lower 95% bound is positive.'
    report(dict(winner=meta['winner'],errors=errors,decision=decision,panels=panels))
    print('audit',len(issued),len(errors),decision)


def main():
    mode=sys.argv[1] if len(sys.argv)>1 else 'start'
    require(mode in ('start','audit','--continue-unissued'),'mode')
    if mode=='start':OUT.mkdir(parents=True)
    lock=(OUT/'lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(len(set(order()))==576 and len(DEV)==12 and len(DOC['episodes'])==48,'panel size')
    if mode=='audit':audit();return
    log=segment();require(len(log)==50,'wrong cap')
    keep=[x for x in log if x['status']=='keep'];base=WORK/str(keep[0]['run']);chosen=WORK/str(keep[-1]['run'])
    freeze,road=reference(base);result=load(chosen/'result.json')
    require(keep[-1]['metric']==max(x['metric'] for x in keep) and not result['veto'],'selection')
    require(result['source']==sha(POLICY) and result['binary']==sha(chosen/'service_dispatch'),'winner drift')
    require(not sp.check_output(['git','status','--porcelain','--','src/service','bench/service','wave6c.json']),'dirty protocol')
    if mode=='start':sp.run(['git','tag',TAG,'HEAD'],check=True)
    selectors=dict(road='road',myopic='myopic',economic='economic',hybrid=freeze['hybrid'],winner=result['mode'],outsource='outsource')
    binaries={m:(chosen if m=='winner' else base)/'service_dispatch' for m in selectors}
    if mode=='start':
        saved=load(chosen/(result['mode']+'.json'))
        name,seed=DOC['example'];t=next(x for x in saved if (x['day'],x['seed'])==(name,seed))
        save(OUT/'example.json',play(next(r for r in DEV if r['id']==name),seed,record=t['decisions'],example=True))
        save(OUT/'development.json',dict(controls=load(base/'controls.json'),selected=result,freeze=freeze))
        save(OUT/'road-dev.json',road)
    files=['wave6c.json','src/service/search.rs','report/wave6c/example.json','report/wave6c/development.json','report/wave6c/road-dev.json',*DOC['protocol']]
    files+=['bench/road/data/'+a+'.json' for a in DOC['roads']]
    meta=dict(baseline=keep[0]['run'],winner=keep[-1]['run'],tag=sp.check_output(['git','rev-parse',TAG],text=True).strip(),
              hashes={p:sha(ROOT/p) for p in files},binaries={m:sha(p) for m,p in binaries.items()},selectors=selectors)
    if mode=='start':
        save(OUT/'meta.json',meta)
        for name in ('issued','raw'):(OUT/(name+'.jsonl')).touch(exist_ok=False)
    else:require(meta==load(OUT/'meta.json'),'recovery refused')
    issued,_=journal();rows={r['id']:r for r in DOC['episodes'] if r['split']!='dev'}
    with (OUT/'issued.jsonl').open('a') as gate,(OUT/'raw.jsonl').open('a') as output:
        for name,s,m in list(order())[len(issued):]:
            durable(gate,[name,s,m])
            try:t=play(rows[name],s,binaries[m],selectors[m])
            except Exception as e:t=dict(day=name,seed=s,error=repr(e))
            durable(output,dict(t,method=m));print(name,s,m,t.get('error','verified'))
    audit();print('REPORT COMPLETE')


if __name__=='__main__':main()
