"""External benchmark. Only sanitized numeric input crosses the process boundary."""
import hashlib
import json
import math
import os
from pathlib import Path
import select
import shutil
import statistics as st
import subprocess as sp
import sys
from verify import require, validate, verify

manifest = json.loads(Path('manifest.json').read_text())
rows = manifest['instances']
require(len(set(r['id'] for r in rows)) == len(rows) == 24 and manifest['budget_ms']==1000, 'protocol')
store = Path('target/results').absolute()
store.mkdir(exist_ok=True, parents=True)


def run(binary, row, seed, moves=None):
    problem = validate(row)
    xy, demands, cap = problem
    payload = str(cap)+'\n'+''.join(f'{x} {y} {q}\n' for (x,y),q in zip(xy,demands))
    mode = ['--ms','1000'] if moves is None else ['--moves',str(moves)]
    with sp.Popen([binary,str(seed),*mode],cwd=store,env={},bufsize=0,stdin=sp.PIPE,stdout=sp.PIPE) as proc:
        try:
            proc.stdin.write(payload.encode()); proc.stdin.close(); proc.stdin = None
            require(select.select([proc.stdout],[],[],3)[0], 'startup timeout')
            require(proc.stdout.readline()==b'READY\n','missing handshake')
            # Allow bounded IPC/exit overhead; the immutable Rust caller times solve alone.
            out,_ = proc.communicate(timeout=1.1 if moves is None else 60)
        except BaseException:
            proc.kill(); proc.wait(); raise
    require(proc.returncode==0,'solver failure')
    header,*lines,end = out.decode().splitlines()
    ns,count = map(int,header.split())
    require(end=='END' and ns>0 and count>=0 and (ns<10**9 if moves is None else count<=moves),'late or incomplete')
    routes = [list(map(int,line.split())) for line in lines]
    cost = verify(problem,routes)
    bks = row['bks']
    if cost < bks:
        # A separate floating-point calculation, including service and capacity checks.
        require(sorted(i for r in routes for i in r[1:-1])==list(range(1,len(xy))), 'coverage')
        require(all(sum(demands[i] for i in r)<=cap for r in routes),'load')
        require(sum(round(math.dist(xy[i],xy[j])) for r in routes for i,j in zip(r,r[1:]))==cost,'negative gap recheck')
    gap = 100*(cost-bks)/bks
    print(f"{row['id']} seed={seed} cost={cost} BKS={bks} gap={gap:.4f}% {ns/1e6:.3f}ms",flush=True)
    return dict(id=row['id'],seed=seed,cost=cost,bks=bks,gap=gap,ms=ns/1e6,moves=count,routes=routes)


def score(results):
    require(len(results)==12,'partial split')
    return st.mean(r['gap'] for r in results)


def svg(a,b):
    require(a['id']==b['id'],'different maps')
    xy,_,_ = validate(next(row for row in rows if row['id']==a['id']))
    lines=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1120 610"><rect width="100%" height="100%" fill="white"/>']
    for offset,label,res in [(24,'Baseline',a),(584,'Champion',b)]:
        pts=[(offset+x/2,570-y/2) for x,y in xy]
        lines.append(f'<text x="{offset}" y="32" font-family="sans-serif" font-size="18">{label} · {a["id"]} · {res["cost"]} · {res["gap"]:.3f}% gap</text>')
        for k,r in enumerate(res['routes']):
            points=' '.join('%g,%g'%pts[i] for i in r)
            lines.append(f'<polyline fill="none" stroke="hsl({k*137%360},75%,40%)" stroke-width="1.6" points="{points}"/>')
        for i,(x,y) in enumerate(pts):
            lines.append(f'<circle cx="{x}" cy="{y}" r="{2 if i else 6}"/>')
    return '\n'.join(lines+['</svg>'])


def key(code):
    return hashlib.sha256(code).hexdigest()


def measure():
    dev = [r for r in rows if r['split']=='dev']
    current = key(Path('src/lib.rs').read_bytes())
    prior = key(sp.check_output(['git','show','HEAD:src/lib.rs']))
    binary = store/current
    shutil.copy2('target/release/tourmill',binary)
    def panel(exe):
        return [run(exe,r,r['seeds'][0]) for r in dev]
    result = panel(binary)
    mean = score(result)
    prev = store/(prior+'.json')
    if prior!=current and prev.exists():
        gain = score(json.loads(prev.read_text()))-mean
        if 0 < gain < 0.20:
            control = panel(store/prior)
            repeat = panel(binary)
            delta = score(control)-score(repeat)
            print(f'Paired rerun gain: {delta:.6f} pp')
            (store/(current+'.pair')).write_text(json.dumps([control,repeat]))
            print(f'METRIC paired_gain_pp={delta:.8f}')
    (store/(current+'.json')).write_text(json.dumps(result))
    gaps = [x['gap'] for x in result]
    print(f'METRIC mean_gap_pct={mean:.9f}')
    print(f'METRIC worst_gap_pct={max(gaps):.9f}')
    print(f'METRIC median_gap_pct={st.median(gaps):.9f}')
    print(f'METRIC feasible_count={len(result)}')
    print('METRIC max_solve_ms=%.6f'%max(x['ms'] for x in result))
    print('METRIC moves_per_sec=%.2f'%(1000*sum(x['moves'] for x in result)/sum(x['ms'] for x in result)))


if __name__=='__main__':
    if len(sys.argv)==1:
        measure()
    else:
        row = next(r for r in rows if r['id']==sys.argv[1] and r['split']=='dev')
        print(json.dumps(run(Path('target/release/tourmill').resolve(),row,row['seeds'][0],int(sys.argv[2]))))
