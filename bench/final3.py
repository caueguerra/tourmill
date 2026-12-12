"""One-shot Wave 3: never re-run an issued trial, even after interruption."""
from fast import *
from report3 import summarize

log=history()
require([r['run'] for r in log]==list(range(1,151)), 'not at global cap')
kept=[r for r in log[100:] if r['status']=='keep']
win=min(kept,key=lambda r:r['metric'])
selected=root/str(win['run'])
require(signature()==signature('HEAD')==(selected/'source').read_text(), 'source drift')
require(not sp.check_output(['git','status','--porcelain','--','src','Cargo.toml','Cargo.lock']),'solver dirty')
out=Path('report/wave3')
tag='tourmill-wave3-champion'
if not sp.check_output(['git','tag','-l',tag]).strip():
    sp.run(['git','tag',tag,'HEAD'],check=True)
require(signature(tag)==signature(),'tag mismatch')
old={r['id'] for f in ('manifest.json','wave2.json') for r in json.load(open(f))['instances']}
rows=[r for r in manifest['instances'] if r['split']=='holdout3']
require(len({r['id'] for r in rows}-old)==len(rows)==20 and all(len(set(r['seeds']))==3 for r in rows),'fresh split')
methods={'original':root/'original','adapted':root/'adapted','wave3':selected/'solver','pyvrp':'pyvrp','hgs':'hgs'}
for k in ['original','adapted','wave3']:
    require(os.access(methods[k],os.X_OK),k)
out.mkdir(exist_ok=True)
import fcntl
lock=(out/'lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
raw=out/'raw.jsonl';journal=out/'issued.jsonl'
meta=dict(run=win['run'],source=signature(),binaries={k:sha(p) for k,p in methods.items() if isinstance(p,Path)},manifest=sha(Path('wave3.json')))
if (out/'meta.json').exists():
    require(sys.argv[1:]==['--continue-unissued'] and json.loads((out/'meta.json').read_text())==meta,'no automatic rerun')
else:
    (out/'meta.json').write_text(json.dumps(meta,indent=2))
issued={tuple(json.loads(l)) for l in journal.read_text().splitlines()} if journal.exists() else set()
with raw.open('a') as f,journal.open('a') as gate:
    for i,row in enumerate(rows):
        for j,seed in enumerate(row['seeds']):
            for t,ms in enumerate(budgets):
                names=list(methods);k=(i+j+t)%len(names)
                for name in names[k:]+names[:k]:
                    token=(row['id'],seed,ms,name)
                    if token in issued:continue
                    print(json.dumps(token),file=gate,flush=True);os.fsync(gate.fileno())
                    try:
                        result=run(methods[name],row,seed,ms)
                    except Exception as e:
                        result=dict(id=row['id'],seed=seed,budget=ms,error=repr(e))
                    print(json.dumps(dict(method=name,**result)),file=f,flush=True)
                    if 'error' in result:print('rejected',token,result['error'])
        print('completed',i+1,'of',len(rows))
summarize(out)
print('REPORT COMPLETE')
