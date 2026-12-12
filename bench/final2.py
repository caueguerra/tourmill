"""Final holdout, after #100 only. No retries or solver selection."""
from wave2 import rows,history,work,signature,external,run,require,Path,json,st
import measure
import random
import subprocess as sp

require([e['run'] for e in history()]==list(range(1,101)),'not at cap')
require(signature()==signature('tourmill-wave2-champion'),'source drift')
old={r['id'] for r in measure.rows}
hold=[r for r in rows if r['split']=='holdout2']
require(len({r['id'] for r in hold}-old)==len(hold)==20 and all(len(r['seeds'])==3 for r in hold),'split')
programs={'wave1':work/signature('tourmill-champion'),'wave2':work/signature('tourmill-wave2-champion')}
if (work/'external.json').exists():
    programs['pyvrp']=external
out=Path('report/wave2');out.mkdir()
measure.rows=hold  # plotting lookup only
results={k:[] for k in programs};errors=[]
with (out/'raw.jsonl').open('x') as f:
    for i,r in enumerate(hold):
        for j,seed in enumerate(r['seeds']):
            names=list(programs);k=(i+j)%len(names)
            for name in names[k:]+names[:k]:
                try:
                    x=run(programs[name],r,seed);results[name].append(x)
                except Exception as exc:
                    x=dict(id=r['id'],seed=seed,error=repr(exc));errors.append([name,x])
                print(json.dumps(dict(solver=name,**x)),file=f,flush=True)

def ci(means):
    # Paired cluster bootstrap, resample maps with all three seeds intact.
    rng=random.Random(1977)
    sims=sorted(st.mean(rng.choices(means,k=len(means))) for _ in range(10000))
    return [sims[249],sims[9749]]

def groups(values):
    return [st.mean(values[i:i+3]) for i in range(0,60,3)]

def wtl(d):
    return [sum(x>0 for x in d),sum(x==0 for x in d),sum(x<0 for x in d)]

summary=dict(errors=errors,solvers={},comparisons={},maps=[])
for name,res in results.items():
    if len(res)!=60: continue
    g=[x['gap'] for x in res];ms=[x['ms'] for x in res]
    summary['solvers'][name]=dict(mean=st.mean(g),median=st.median(g),worst=max(g),mean_ms=st.mean(ms),max_ms=max(ms),ci95=ci(groups(g)),seed_variance=st.mean(st.variance(g[i:i+3]) for i in range(0,60,3)))
for name in ('wave1','pyvrp'):
    if not {name,'wave2'}<=summary['solvers'].keys(): continue
    delta=[a['gap']-b['gap'] for a,b in zip(results[name],results['wave2'])]
    summary['comparisons'][name]=dict(gain=st.mean(delta),ci95=ci(groups(delta)),pairs=wtl(delta),maps=wtl(groups(delta)))
require('wave1' in summary['comparisons'],'incomplete primary evaluation')
for i,r in enumerate(hold):
    block={n:results[n][3*i:3*i+3] for n in summary['solvers']}
    row=dict(id=r['id'],means={n:st.mean(x['gap'] for x in vals) for n,vals in block.items()})
    for n in summary['comparisons']:
        row[n]=wtl([a['cost']-b['cost'] for a,b in zip(block[n],block['wave2'])])
    summary['maps'].append(row)
    a,b=max(zip(block['wave1'],block['wave2']),key=lambda ab:abs(ab[0]['gap']-ab[1]['gap']))
    svg=measure.svg(a,b).replace('Baseline','Wave 1').replace('Champion','Wave 2')
    (out/(r['id']+'.svg')).write_text(svg.replace('</svg>',f'<text x="20" y="598">Paired seed {a["seed"]}</text></svg>'))
(out/'summary.json').write_text(json.dumps(summary,indent=2))
print(summary['solvers'],summary['comparisons'])
