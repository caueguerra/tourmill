"""Once-only evaluation, with exclusive lock and fsynced pre-issue records."""
import fcntl
from tw_measure import *
from tw_report import report

log=history();require([x['run'] for x in log]==list(range(1,201)), 'not at cap')
keeps=[x for x in log[150:] if x['status']=='keep']
baseline=keeps[0]['run'];winner=min(keeps,key=lambda x:x['metric'])['run']
require((root/str(winner)/'source').read_text()==sha(Path('src/vrptw.rs')), 'source drift')
require(not sp.check_output(['git','status','--porcelain','--','src','Cargo.toml','Cargo.lock']),'dirty source')
for tag in ('tourmill-wave4-baseline','tourmill-wave4-champion'):
    if tag.endswith('champion') and not sp.check_output(['git','tag','-l',tag]).strip():
        sp.run(['git','tag',tag,'HEAD'],check=True)
    import hashlib
    actual=hashlib.sha256(sp.check_output(['git','show',tag+':src/vrptw.rs'])).hexdigest()
    require(actual==(root/str(baseline if tag.endswith('baseline') else winner)/'source').read_text(),tag)
rows=[r for r in manifest['instances'] if r['split']=='holdout']
require(len({r['id'] for r in rows+dev})==30 and len(rows)==18 and all(len(set(r['seeds']))==3 for r in rows),'split')
programs={'baseline':root/str(baseline)/'tourmill','champion':root/str(winner)/'tourmill'}
peer_results=list(map(json.loads,(root/str(baseline)/'peer.jsonl').read_text().splitlines()))
peer_ok=len(peer_results)==12 and all('error' not in t for t in peer_results)
metadata=dict(baseline=baseline,winner=winner,manifest=sha(Path('wave4.json')),
              binaries={k:sha(p) for k,p in programs.items()},peer=peer_ok,
              scripts={p:sha(Path('bench')/p) for p in ('tw_final.py','tw_verify.py','tw_measure.py','tw_peer.py')})
if peer_ok: programs['pyvrp']='pyvrp'
out=Path('report/wave4');out.mkdir(exist_ok=True)
lock=(out/'lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
meta=out/'meta.json';journal=out/'issued.jsonl';raw=out/'raw.jsonl'
if meta.exists():
    require(sys.argv[1:]==['--continue-unissued'] and json.loads(meta.read_text())==metadata,'not safe to continue')
    require(journal.exists() and raw.exists(),'missing evidence')
else:
    require(not journal.exists() and not raw.exists() and len(sys.argv)==1,'unexpected state')
    with meta.open('x') as f: json.dump(metadata,f,indent=2); f.flush(); os.fsync(f.fileno())
order=[]
for i,r in enumerate(rows):
    for j,seed in enumerate(r['seeds']):
        names=list(programs);shift=(i+j)%len(names)
        for name in names[shift:]+names[:shift]:order.append((r['id'],seed,name))
issued=[tuple(json.loads(l)) for l in journal.read_text().splitlines()] if journal.exists() else []
require(issued==order[:len(issued)],'unexpected issuance sequence')
if raw.exists():
    seen=[(r['id'],r['seed'],r['method']) for r in map(json.loads,raw.read_text().splitlines())]
    require(len(set(seen))==len(seen) and set(seen)<=set(issued),'orphan or duplicate result')
with raw.open('a') as f,journal.open('a') as gate:
    for ident,seed,name in order[len(issued):]:
        row=next(r for r in rows if r['id']==ident)
        print(json.dumps([ident,seed,name]),file=gate,flush=True);os.fsync(gate.fileno())
        try: t=run(programs[name],row,seed)
        except Exception as exc: t=dict(id=ident,seed=seed,error=repr(exc))
        print(json.dumps(dict(method=name,**t),separators=(',',':')),file=f,flush=True);os.fsync(f.fileno())
        print(ident,seed,name,t.get('error','verified'))
report(out)
print('REPORT COMPLETE')
