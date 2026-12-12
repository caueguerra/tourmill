"""Only the native autoresearch tool starts development panels."""
import json
import shutil
import sys
from score import ROOT, WORK, DEV, MANIFEST, HYBRIDS, paired, play, require, sha
from run import history

METRIC='robust_lift_usd_day'
POLICY=ROOT/'src/service/search.rs'


def load(p):return json.loads(p.read_text())


def save(p,obj):
    with p.open('x') as f:json.dump(obj,f,separators=(',',':'));f.write('\n')


def segment():
    log=history()
    require([x['run'] for x in log]==list(range(1,len(log)+1)) and 350<=len(log)<=400,'numbering')
    require(load(ROOT/'.auto/config.json')['maxIterations']==50,'segment cap')
    return log[350:]


def reference(base):
    meta=load(base/'freeze.json')
    for name,h in meta['hashes'].items():require(sha(base/name)==h,'control drift '+name)
    require(sha(MANIFEST)==meta['manifest'],'split drift')
    return meta,load(base/'road.json')


def measure():
    log=segment();n=351+len(log);require(n<=400,'finished')
    out=WORK/str(n);out.mkdir()
    exe=out/'service_dispatch';shutil.copy2(WORK/'release/service_dispatch',exe)
    keep=[x for x in log if x['status']=='keep']
    def run(mode):
        panel=[play(r,s,exe,mode) for r in DEV for s in r['policy_seeds']]
        save(out/(mode+'.json'),panel)
        return panel
    if not keep:
        road=run('road')
        controls={}
        for name in ['road','economic','myopic',*HYBRIDS]:
            assessment=paired(road if name=='road' else run(name),road,DEV)
            controls[name]=assessment
            print(name,assessment['metrics'][METRIC],assessment['flags'])
        require(controls['road']['metrics'][METRIC]==0 and not controls['road']['flags'],'road qualification')
        def key(k):
            a=controls[k];x=a['metrics']
            return (not a['flags'],min(0,x['completed']-controls['road']['metrics']['completed']),x[METRIC])
        hybrid=max(HYBRIDS,key=key)
        save(out/'controls.json',controls)
        names=['service_dispatch','controls.json',*(m+'.json' for m in controls)]
        save(out/'freeze.json',dict(manifest=sha(MANIFEST),hybrid=hybrid,hashes={k:sha(out/k) for k in names}))
        result=controls['road'];mode='road'
    else:
        base=WORK/str(keep[0]['run']);_,road=reference(base)
        mode='candidate';result=paired(run(mode),road,DEV)
    info=result['metrics'];veto=list(result['flags'])
    if keep and info[METRIC]>keep[-1]['metric']+1e-9:
        old=WORK/str(keep[-1]['run']);prev=load(old/'result.json')
        require(sha(old/'service_dispatch')==prev['binary'],'incumbent drift')
        arms=[[],[]]
        for i,r in enumerate(DEV):
            for j,s in enumerate(r['policy_seeds']):
                for k in ((0,1) if (i+j)%2 else (1,0)):
                    arms[k].append(play(r,s,[old/'service_dispatch',exe][k],[prev['mode'],mode][k]))
        save(out/'confirmation.json',arms)
        a,b=[paired(t,road,DEV) for t in arms]
        result['confirmation']=[a,b]
        veto.extend('paired '+f for arm in (a,b) for f in arm['flags'])
        info['paired_gain']=b['metrics'][METRIC]-a['metrics'][METRIC]
        if info['paired_gain']<=1e-9:veto.append('unconfirmed win')
    result.update(mode=mode,source=sha(POLICY),binary=sha(exe),veto=veto)
    save(out/'result.json',result)
    for k in ['nominal','no_disruption','no_overtime','neither','urgent_service','dense_service','expensive_service',
              'low_service','service','excluding_requests','completed','rejections','mandatory_canceled','fees_usd',
              'truck_hours','paid_hours','km','churn','p95_ms','max_ms','failures','regressed_days','paired_gain',METRIC]:
        if k in info:print(f'METRIC {k}={info[k]:.12f}')


def check():
    out=WORK/str(351+len(segment()))
    result=load(out/'result.json')
    require(result['source']==sha(POLICY) and result['binary']==sha(out/'service_dispatch'),'build drift')
    if result['veto']:sys.exit('Selection veto: '+'; '.join(result['veto']))


if __name__=='__main__':
    if sys.argv[1:]==['check']:check()
    else:measure()
