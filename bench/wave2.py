"""Frozen Wave 2 driver. Use the original caller, watchdog and verifier unchanged."""
from measure import Path, key, run, require, json, shutil, sp, st
import math

rows=json.loads(Path('wave2.json').read_text())['instances']
dev=[r for r in rows if r['split']=='dev']
work=Path('target/wave2').absolute()
work.mkdir(parents=True,exist_ok=True)
external=Path('bench/external.sh').resolve()

def history():
    return [e for e in map(json.loads,Path('.auto/log.jsonl').read_text().splitlines()) if 'run' in e]

def signature(rev=None):
    if rev:
        paths=sp.check_output(['git','ls-tree','-r','--name-only',rev,'src'],text=True).splitlines()
        files=[(p,sp.check_output(['git','show',rev+':'+p])) for p in paths]
    else:
        files=[(str(p),p.read_bytes()) for p in sorted(Path('src').rglob('*.rs'))]
    return key(b''.join(p.encode()+b'\0'+b+b'\0' for p,b in sorted(files)))

def panel(exe):
    return [run(exe,r,s) for r in dev for s in r['seeds']]

def stats(res):
    require([(x['id'],x['seed']) for x in res]==[(r['id'],s) for r in dev for s in r['seeds']] and len(res)==24,'incomplete panel')
    g=[x['gap'] for x in res]
    return dict(mean_gap_pct=st.mean(g),median_gap_pct=st.median(g),worst_gap_pct=max(g),
                seed_variance=st.mean(st.variance(g[i:i+2]) for i in range(0,len(g),2)),
                seed_1729_pct=st.mean(g[::2]),seed_65537_pct=st.mean(g[1::2]),
                feasible_count=len(res),max_solve_ms=max(x['ms'] for x in res),
                moves_per_sec=1000*sum(x['moves'] for x in res)/sum(x['ms'] for x in res))

def measure():
    count=len(history())
    require(50<=count<100 and json.loads(Path('.auto/config.json').read_text())['maxIterations']==50,'segment cap')
    require(len(dev)==12 and all(r['seeds']==[1729,65537] for r in dev),'panel')
    prior=signature('HEAD');current=signature()
    if count==50:
        require(current==signature('tourmill-champion'),'wrong Wave 1 revision')
    exe=work/current
    shutil.copy2('target/release/tourmill',exe)
    result=panel(exe);metrics=stats(result)
    payload=dict(source=current,results=result)
    if count in (50,51):
        try:
            comparison=panel(external)
            metrics['pyvrp_mean_pct']=stats(comparison)['mean_gap_pct']
            (work/'external.json').write_text(json.dumps(comparison))
        except Exception as exc:
            (work/f'external-error-{count+1}.txt').write_text(repr(exc));print('Comparator failed:',repr(exc))
    else:
        old=json.loads((work/(prior+'.json')).read_text())
        delta=stats(old)['mean_gap_pct']-metrics['mean_gap_pct']
        if current!=prior and 0<delta<=0.20:
            control=[];repeat=[]
            for i,r in enumerate(dev):
                for j,s in enumerate(r['seeds']):
                    order=[(work/prior,control),(exe,repeat)]
                    for binary,out in (order if (i+j)%2 else reversed(order)):
                        out.append(run(binary,r,s))
            payload.update(control=control,repeat=repeat)
            metrics['paired_gain_pp']=stats(control)['mean_gap_pct']-stats(repeat)['mean_gap_pct']
    (work/(current+'.json')).write_text(json.dumps(result))
    (work/f'run-{count+1}.json').write_text(json.dumps(payload))
    for name,value in metrics.items():
        require(math.isfinite(value),'nonfinite score')
        print(f'METRIC {name}={value:.9f}')

if __name__=='__main__':
    measure()
