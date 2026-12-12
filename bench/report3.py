"""Recompute tables, CIs and SVGs from durable trials. Does not launch solvers."""
from fast import *
import random
from collections import Counter


def ci(vals):
    rng=random.Random(3107)
    sims=sorted(sum(rng.choices(vals,k=len(vals)))/len(vals) for _ in range(10000))
    return [sims[249],sims[9749]]


def tally(vals):
    return [sum(x>0 for x in vals),vals.count(0),sum(x<0 for x in vals)]


def demo(out,row,results):
    xy,_,_=validate(row);init=results[-1]
    panes=[('Construction',init['initial'],init['initial_cost'])]+[(str(r['budget'])+' ms',r['routes'],r['cost']) for r in results]
    lines=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1320 955"><rect width="100%" height="100%" fill="#f6f8fa"/>',f'<text x="20" y="30" font-family="sans-serif" font-size="19">{row["id"]} · seed {init["seed"]} · independent deadline runs, not one continuous trace</text>']
    for i,(title,routes,cost) in enumerate(panes):
        x=20+440*(i%3);y=75+455*(i//3)
        lines.append(f'<text x="{x}" y="{y-10}" font-family="sans-serif" font-size="16">{title} · {cost} · {100*(cost/row["bks"]-1):.3f}% gap</text>')
        pts=[(x+a*.4,y+400-b*.4) for a,b in xy]
        for r in routes:
            path=' '.join('%g,%g'%pts[v] for v in r)
            lines.append(f'<polyline fill="none" stroke="hsl({min(r[1:-1])*137%360},70%,40%)" stroke-width="1.5" points="{path}"/>')
        for j,(a,b) in enumerate(pts):lines.append(f'<circle cx="{a}" cy="{b}" r="{1.8 if j else 5}"/>')
    (out/'routes.svg').write_text('\n'.join(lines+['</svg>']))


def summarize(out):
    rows=[r for r in manifest['instances'] if r['split']=='holdout3']
    inputs={r['id']:validate(r) for r in rows}
    methods=['original','adapted','wave3','pyvrp','hgs']
    records={};fail=[]
    for r in map(json.loads,(out/'raw.jsonl').read_text().splitlines()):
        key=r['id'],r['seed'],r['budget'],r['method']
        require(key not in records,'duplicate')
        records[key]=r
    trials=[(r['id'],s) for r in rows for s in r['seeds']]
    expected={(i,s,b,m) for i,s in trials for b in budgets for m in methods}
    require(set(records)<=expected and len(expected)==1500,'protocol')
    refs={r['id']:r['bks'] for r in rows}
    for token in sorted(expected):
        r=records.get(token,{'error':'missing'})
        if 'error' in r:
            require('gap' not in r,'invalid scored');fail.append([*token,r['error']]);continue
        cost=verify(inputs[r['id']],r['routes']);bks=refs[r['id']]
        require(cost==r['cost'] and r['bks']==bks and 0<r['ms']<r['budget'] and math.isclose(100*(cost-bks)/bks,r['gap'],abs_tol=1e-10),'audit')
        if 'initial' in r:require(verify(inputs[r['id']],r['initial'])==r['initial_cost']>=cost,'initial')
    def values(m,b):return [records.get((i,s,b,m),{}) for i,s in trials]
    curves=[];comparisons=[];maps=[]
    group=lambda a:[st.mean(a[j:j+3]) for j in range(0,60,3)]
    for m in methods:
        for b in budgets:
            panel=values(m,b);valid=[x for x in panel if 'gap' in x];times=[x['ms'] for x in panel if 'ms' in x]
            row=dict(method=m,budget=b,valid=len(valid),mean_ms=st.mean(times) if times else None,max_ms=max(times,default=None))
            if len(valid)==60:
                g=[x['gap'] for x in valid];row.update(mean=st.mean(g),median=st.median(g),worst=max(g),ci=ci(group(g)),seed_sd=st.mean(st.stdev(g[i:i+3]) for i in range(0,60,3)))
                if 'first' in valid[0]: row.update(first_ms=st.mean(x['first'] for x in valid),best_ms=st.mean(x['best'] for x in valid))
            curves.append(row)
            if m=='wave3':continue
            for budget in ([b,100] if b==1000 else [b]):
                pairs=list(zip(panel,values('wave3',budget)))
                delta=[a['gap']-c['gap'] if 'gap' in a and 'gap' in c else None for a,c in pairs]
                record=dict(control=m,control_ms=b,wave3_ms=budget,valid=60-delta.count(None))
                if None not in delta:
                    record.update(gain=st.mean(delta),ci=ci(group(delta)),pairs=tally(delta),maps=tally(group(delta)))
                comparisons.append(record)
                for j,r in enumerate(rows):
                    d=delta[3*j:3*j+3];ok=[v for v in d if v is not None]
                    maps.append(dict(id=r['id'],control=m,control_ms=b,wave3_ms=budget,wtl=tally(ok),missing=3-len(ok),gain=st.mean(ok) if len(ok)==3 else None))
    summary=dict(curves=curves,comparisons=comparisons,failures=fail)
    for name,data in [('summary',summary),('maps',maps)]: (out/(name+'.json')).write_text(json.dumps(data,indent=2))
    for row in rows:
        panel=[records.get((row['id'],row['seeds'][0],b,'wave3'),{}) for b in budgets]
        if all('gap' in r and 'initial' in r for r in panel):demo(out,row,panel);break
    lines=['# Wave 3 · one-shot frontier','','Gaps in percent. No score for an incomplete panel. Times include recorded overruns.','',
           '| Solver | Budget ms | On time | Mean | Median | Worst | Mean / max ms |','|---|---:|---:|---:|---:|---:|---:|']
    for r in curves:
        vals=' | '.join(f'{r[k]:.4f}' if k in r else '—' for k in ('mean','median','worst'))
        lines.append(f"| {r['method']} | {r['budget']} | {r['valid']}/60 | {vals} | {r['mean_ms'] or 0:.2f} / {r['max_ms'] or 0:.2f} |")
    lines+=['','Paired gains are comparator minus Wave 3, in percentage points. 95% bootstrap intervals resample 20 maps with all seeds together (10,000 draws).','','| Control | Control ms | Wave 3 ms | Gain [95% CI] | Map W/T/L | Seed W/T/L |','|---|---:|---:|---:|---:|---:|']
    for r in comparisons:
        text=f"{r['gain']:.4f} [{r['ci'][0]:.4f}, {r['ci'][1]:.4f}] | {r['maps']} | {r['pairs']}" if 'gain' in r else 'incomplete | — | —'
        lines.append(f"| {r['control']} | {r['control_ms']} | {r['wave3_ms']} | {text} |")
    lines+=['',f'{len(fail)} rejected or missing trials. [Details](summary.json) · [Per-map W/T/L](maps.json) · [Routes](routes.svg) · [Raw](raw.jsonl)']
    (out/'README.md').write_text('\n'.join(lines)+'\n')

if __name__=='__main__':summarize(Path('report/wave3'))
