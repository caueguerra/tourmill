"""Wave 3 fixed-budget evaluator. All solver processes start fresh."""
import json, math, os, select, shutil, statistics as st, subprocess as sp, sys
from pathlib import Path
from verify import require, validate, verify, sha
from wave2 import signature, history

base=Path.cwd()
root=base/'target/fast';root.mkdir(exist_ok=True)
manifest=json.loads(Path('wave3.json').read_text());budgets=manifest['budgets_ms']
dev=[r for r in manifest['instances'] if r['split']=='dev']
require(len(dev)==12 and all(r['seeds']==[1729,65537] for r in dev),'panel')
threads={k:'1' for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','VECLIB_MAXIMUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']}
threads['MPLCONFIGDIR']=str(root/'mpl')


def controls():
    # Derive both builds directly from the immutable Wave 2 tree, outside src.
    path=root/'controls';path.mkdir(exist_ok=True)
    for f in ['Cargo.toml','Cargo.lock','src/main.rs','src/lib.rs','src/pool.rs']:
        (path/f).parent.mkdir(exist_ok=True)
        (path/f).write_bytes(sp.check_output(['git','show','tourmill-wave2-champion:'+f]))
    for name in ('original','adapted'):
        if name=='adapted':
            lib=path/'src/lib.rs';text=lib.read_text();needle='t.saturating_sub(Duration::from_millis(35))'
            require(text.count(needle)==1,'margin source')
            lib.write_text(text.replace(needle,'t.saturating_sub((t * 35 / 1000).max(Duration::from_millis(4)))'))
        sp.run(['cargo','build','--release','--locked','--quiet'],cwd=path,check=True)
        shutil.copy2(path/'target/release/tourmill',root/name)


def run(exe,row,seed,ms,problem=None):
    xy,q,cap=problem if problem is not None else validate(row)
    external=exe in ['pyvrp','hgs','old','old-small']
    if external:
        py='pyvrp' if exe.startswith('old') else 'fastpy'
        cmd=[base/f'target/{py}/bin/python',base/'bench/competitors3.py',exe,str(seed),str(ms)]
    else:
        cmd=[exe,str(seed),'--ms',str(ms)]
    payload=(str(cap)+'\n'+''.join(f'{x} {y} {a}\n' for (x,y),a in zip(xy,q))).encode()
    with sp.Popen(cmd,stdin=sp.PIPE,stdout=sp.PIPE,env=threads,cwd=root,bufsize=0) as proc:
        try:
            require(proc.stdin.write(payload)==len(payload),'partial write');proc.stdin.close();proc.stdin=None
            require(select.select([proc.stdout],[],[],10)[0] and proc.stdout.readline()==b'READY\n','startup')
            output,_=proc.communicate(timeout=ms/1000+0.15)
        except BaseException:
            proc.kill();proc.wait();raise
    require(proc.returncode==0,'solver exit '+str(proc.returncode))
    header,*lines,end=output.decode().splitlines();ns,count,*extra=map(int,header.split())
    require(end=='END' and count>=0 and ns>0,'incomplete')
    initial=None
    if 'INITIAL' in lines:
        split=lines.index('INITIAL')
        initial=[list(map(int,line.split())) for line in lines[split+1:]]
        lines=lines[:split]
    routes=[list(map(int,line.split())) for line in lines]
    cost=verify((xy,q,cap),routes)
    record=dict(id=row['id'],seed=seed,budget=ms,ms=ns/1e6,moves=count,routes=routes,cost=cost)
    if external:
        require(extra==[cost],f'library distance mismatch: {extra} vs {cost}')
    elif extra:
        first,best,claimed=extra
        require(0<=first<=best<=ns and claimed==cost,'bad incumbent telemetry')
        initial_cost=verify((xy,q,cap),initial)
        require(initial_cost>=cost,'lost incumbent')
        record.update(first=first/1e6,best=best/1e6,initial=initial,initial_cost=initial_cost)
    if ns>=ms*1_000_000:
        record['error']='deadline exceeded';return record
    if problem is None:
        bks=row['bks']
        if cost<bks:
            require(sum(round(math.dist(xy[i],xy[j])) for r in routes for i,j in zip(r,r[1:]))==cost,'negative gap')
        record.update(bks=bks,gap=100*(cost-bks)/bks)
    return record


def panel(exe,ms):
    return [run(exe,r,seed,ms) for r in dev for seed in r['seeds']]


def mean(res):
    require(len(res) in (24,48) and all('gap' in x for x in res),'invalid/late panel')
    return st.mean(x['gap'] for x in res)


def diagnostics(out):
    # A separate synthetic square with short routes, no benchmark score.
    import random
    rng=random.Random(109);problem=([(0,0)]+[(rng.randrange(1001),rng.randrange(1001)) for _ in range(375)],[0]+[1]*375,4)
    tests=[]
    for name in ['old','old-small','pyvrp','hgs']:
        for ms in (100,1000):
            try:
                t=run(name,{'id':'synthetic'},17,ms,problem)
                tests.append(dict(method=name,ms=t['ms'],budget=ms,routes=len(t['routes']),cost=t['cost'],error=t.get('error')))
            except Exception as exc: tests.append(dict(method=name,budget=ms,error=repr(exc)))
    (out/'diagnostics.json').write_text(json.dumps(tests,indent=2))
    print(tests)


def measure():
    log=history();n=len(log)+1
    require(101<=n<=150 and json.loads(Path('.auto/config.json').read_text())['maxIterations']==50,'cap')
    prev=[x for x in log[100:] if x['status']=='keep']
    out=root/str(n);out.mkdir()
    def save(name,data):
        (out/(name+'.json')).write_text(json.dumps(data))
        return data
    if not prev:
        require(signature()==signature('tourmill-wave2-champion'),'original source required')
        controls();diagnostics(out)
    exe=out/'solver';shutil.copy2('target/release/tourmill',exe)
    (out/'source').write_text(signature())
    trials=save('primary',panel(exe,100)+panel(exe,100));score=mean(trials)
    gaps=[t['gap'] for t in trials]
    metrics=dict(gap_100ms_pct=score,median_gap_pct=st.median(gaps),worst_gap_pct=max(gaps),
                 feasible_count=len(gaps),max_solve_ms=max(t['ms'] for t in trials),
                 repeat_delta_pp=mean(trials[24:])-mean(trials[:24]),seed_sd=st.stdev([st.mean(gaps[i::2]) for i in (0,1)]))
    if 'best' in trials[0]:
        metrics.update(time_to_first_feasible_ms=st.mean(t['first'] for t in trials),time_to_best_ms=st.mean(t['best'] for t in trials))
    candidate=not prev or score<min(r['metric'] for r in prev)
    veto=[]
    if candidate and prev:
        ref=root/str(prev[-1]['run'])/'solver'
        paired=[[],[]]
        for i,r in enumerate(dev):
            for j,seed in enumerate(r['seeds']):
                for k in ((0,1) if (i+j)%2 else (1,0)):
                    paired[k].append(run([ref,exe][k],r,seed,100))
        save('confirmation',paired)
        metrics['paired_gain_pp']=mean(paired[0])-mean(paired[1])
        if metrics['paired_gain_pp']<=0: veto.append('unconfirmed 100ms gain')
    if not prev:
        for name in ['original','adapted']:
            for ms in budgets:
                res=save(f'{name}-{ms}',panel(root/name,ms));print(name,ms,mean(res))
        shutil.copyfile(out/'original-1000.json',root/'guard.json')
    if n in (115,130,145,150):
        for ms in [50,250,500]: metrics[f'gap_{ms}ms_pct']=mean(save(str(ms),panel(exe,ms)))
    if not prev:
        metrics['gap_1000ms_pct']=mean(json.loads((root/'guard.json').read_text()))
    elif (candidate and not veto) or n in (115,130,145,150):
        guard=save('1000',panel(exe,1000));metrics['gap_1000ms_pct']=mean(guard)
        delta=mean(guard)-mean(json.loads((root/'guard.json').read_text()))
        metrics['regression_pp']=delta
        if delta>0.05:
            a=save('control-repeat',panel(root/'original',1000));b=save('guard-repeat',panel(exe,1000))
            metrics['confirmed_regression_pp']=mean(b)-mean(a)
            if metrics['confirmed_regression_pp']>0.05 or (delta+metrics['confirmed_regression_pp'])/2>0.05:
                veto.append('one-second regression')
    save('metrics',metrics)
    (root/'veto').write_text(', '.join(veto))
    for k,v in metrics.items(): print(f'METRIC {k}={v:.9f}')

if __name__=='__main__': measure()
