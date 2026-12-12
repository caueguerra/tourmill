"""Wave 4 measurement. No holdout execution here."""
import json, math, os, select, shutil, statistics as st, subprocess as sp, sys
from tw_verify import Path, load, require, verify, schedule, sha, EPS

root = Path('target/tw').resolve()
manifest = json.loads(Path('wave4.json').read_text())
dev = [r for r in manifest['instances'] if r['split']=='dev']
require(len(dev)==12 and all(r['seeds']==[937,65539] for r in dev) and manifest['limit_ms']==1000 and EPS==manifest['tolerance'], 'protocol')
py = Path('target/fastpy/bin/python').absolute()
peer = Path('bench/tw_peer.py').resolve()
threads = {k:'1' for k in ['OMP_NUM_THREADS','VECLIB_MAXIMUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']}
threads['MPLCONFIGDIR']=str(root/'mpl')

def history():
    return [e for e in map(json.loads,Path('.auto/log.jsonl').read_text().splitlines()) if 'run' in e]

def payload(problem):
    fleet,cap,nodes=problem
    return (f'{fleet} {cap} {len(nodes)}\n'+''.join(' '.join(map(str,v))+'\n' for v in nodes)).encode()

def run(exe,row,seed):
    problem=load(row)
    cmd=[py,peer,str(seed)] if exe=='pyvrp' else [exe,'vrptw',str(seed)]
    data=payload(problem)
    with sp.Popen(cmd,cwd=root,env=threads,stdin=sp.PIPE,stdout=sp.PIPE,bufsize=0) as proc:
        try:
            require(proc.stdin.write(data)==len(data),'short write')
            proc.stdin.close();proc.stdin=None
            require(select.select([proc.stdout],[],[],8)[0] and proc.stdout.readline()==b'READY\n','missing handshake')
            output,_=proc.communicate(timeout=1.10)
        except BaseException:
            proc.kill();proc.wait();raise
    require(proc.returncode==0,'exit '+str(proc.returncode))
    header,*lines,end=output.decode().splitlines()
    ns,first,moves,claimed=map(int,header.split())
    require(end=='END' and ns>0 and 0<=first<=ns and moves>=0,'malformed timing')
    routes=[list(map(int,r.split())) for r in lines]
    result=verify(problem,routes)
    if exe=='pyvrp':
        scale=1000000
        require(claimed==sum(round(math.hypot(problem[2][a][0]-problem[2][b][0],problem[2][a][1]-problem[2][b][1])*scale) for r in routes for a,b in zip(r,r[1:])), 'scaled distance mismatch')
    else: require(first>0 and claimed==-1,'invalid solver output')
    result.update(id=row['id'],seed=seed,ms=ns/1e6,first_ms=first/1e6,moves=moves)
    if ns>=10**9:result['error']='late'
    return result

def key(t):return t['id'],t['seed']

def panel_stats(records):
    require([key(t) for t in records]==[(r['id'],s) for r in dev for s in r['seeds']] and not any('error' in t for t in records),'partial, late or invalid panel')
    refs={r['id']:r for r in dev}
    v=sum(t['vehicles'] for t in records);d=math.fsum(t['distance'] for t in records)
    ref=math.fsum(refs[t['id']]['distance'] for t in records)
    matches=[100*(t['distance']/refs[t['id']]['distance']-1) for t in records if t['vehicles']==refs[t['id']]['vehicles']]
    ms=sum(t['ms'] for t in records)
    stats=dict(fleet_distance_score=v+d/(d+ref),total_vehicles=v,excess_vehicles_vs_bks=v-sum(refs[t['id']]['vehicles'] for t in records),fleet_matches=len(matches),total_distance=d,feasible_count=len(records),max_solve_ms=max(t['ms'] for t in records),time_to_first_feasible_ms=st.mean(t['first_ms'] for t in records),moves_per_ms=sum(t['moves'] for t in records)/ms)
    if matches:stats['matched_gap_pct']=st.mean(matches)
    else: print('matched_gap_pct unavailable (n=0)')
    return stats

def compare(a,b):
    diff={}
    for x,y in zip(a,b):
        require(key(x)==key(y),'misaligned trial')
        name=x['id'];diff.setdefault(name,[]).append(x['vehicles']-y['vehicles'])
    return diff

def measure():
    log=history();n=len(log)+1
    require(151<=n<=200 and json.loads(Path('.auto/config.json').read_text())['maxIterations']==50,'wrong segment')
    out=root/str(n);out.mkdir();exe=out/'tourmill';shutil.copy2('target/release/tourmill',exe)
    (out/'source').write_text(sha(Path('src/vrptw.rs')))
    prev=[x for x in log[150:] if x['status']=='keep']
    def trial(binary,r,seed,label):
        t=run(binary,r,seed)
        with (out/(label+'.jsonl')).open('a') as f:print(json.dumps(t,separators=(',',':')),file=f)
        print(f"{label} {r['id']} {seed} vehicles={t['vehicles']} distance={t['distance']:.5f} wait={t['waiting']:.3f} ms={t['ms']:.4f} first={t['first_ms']:.4f}",flush=True)
        require('error' not in t,'late trial')
        return t
    records=[trial(exe,r,s,'primary') for r in dev for s in r['seeds']]
    stats=panel_stats(records);veto=[];deltas={}
    if not prev:
        with (out/'peer.jsonl').open('x') as f:
            for r in dev:
                try: t=run('pyvrp',r,r['seeds'][0])
                except Exception as exc: t=dict(id=r['id'],error=repr(exc))
                print(json.dumps(t),file=f,flush=True)
    else:
        incumbent=min(prev,key=lambda x:x['metric']);control=root/str(incumbent['run'])
        previous=list(map(json.loads,(control/'primary.jsonl').read_text().splitlines()))
        deltas['primary']=compare(records,previous)
        if stats['fleet_distance_score']<incumbent['metric']:
            a=[];b=[]
            for i,r in enumerate(dev):
                for j,s in enumerate(r['seeds']):
                    arms=[(exe,a,'candidate'),(control/'tourmill',b,'control')]
                    for binary,group,label in (arms if (i+j)%2 else reversed(arms)):
                        group.append(trial(binary,r,s,label))
            sa,sb=panel_stats(a),panel_stats(b);deltas['paired']=compare(a,b)
            stats['paired_vehicle_gain']=sb['total_vehicles']-sa['total_vehicles']
            stats['paired_distance_gain']=sb['total_distance']-sa['total_distance']
            if sa['fleet_distance_score']>=sb['fleet_distance_score']-1e-12:veto.append('paired reversal or tie')
        regressions={k:v for k,v in deltas.get('paired',deltas['primary']).items() if max(v)>0}
        print('fleet regressions (candidate minus incumbent):',regressions)
        stats['regressed_maps']=len(regressions)
    (out/'summary.json').write_text(json.dumps(dict(metrics=stats,vehicle_deltas=deltas,veto=veto),indent=2))
    (root/'veto').write_text(', '.join(veto))
    for k,v in stats.items():print(f'METRIC {k}={v:.14f}')

if __name__=='__main__':measure()
