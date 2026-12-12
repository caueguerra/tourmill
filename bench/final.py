"""One-shot evaluation, not part of model selection."""
from measure import Path, rows, run, st, svg, json, require, sp, key, store

entries=[json.loads(l) for l in Path('.auto/log.jsonl').read_text().splitlines()]
require(sum(e.get('type')!='config' for e in entries)==50,'not at cap')
versions=['tourmill-baseline','HEAD']
programs=[store/key(sp.check_output(['git','show',v+':src/lib.rs'])) for v in versions]
out=Path('report'); out.mkdir(exist_ok=True)
results=[[],[]]; table=[]
for row in rows:
    if row['split']!='holdout': continue
    diffs=[]
    for j,seed in enumerate(row['seeds']):
        for k in (j%2,1-j%2):
            results[k].append(run(programs[k],row,seed))
        a,b=(r[-1] for r in results)
        diffs.append(b['cost']-a['cost'])
        if not j: (out/(row['id']+'.svg')).write_text(svg(a,b))
    table.append([row['id'],*[round(st.mean(x['gap'] for x in r[-3:]),4) for r in results],sum(d<0 for d in diffs),diffs.count(0),sum(d>0 for d in diffs)])
require(len(table)==12 and all(len(x)==36 for x in results),'partial holdout')
summary=[]
for v,res in zip(versions,results):
    gaps=[r['gap'] for r in res]
    summary.append(dict(revision=sp.check_output(['git','rev-parse',v],text=True).strip(),mean=st.mean(gaps),worst=max(gaps),max_ms=max(r['ms'] for r in res)))
(out/'holdout.json').write_text(json.dumps(results))
(out/'summary.json').write_text(json.dumps(dict(summary=summary,rows=table),indent=2))
print(summary,table)
