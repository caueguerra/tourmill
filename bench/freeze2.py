"""Build once from the same official archives, before Wave 2 benchmarking."""
from collections import Counter
import json
import math
import random
import re
import shutil
from verify import Path, parse, reference, require, sha, validate

old = json.loads(Path('manifest.json').read_text())
excluded = {r['id'] for r in old['instances']}
rows = []
for r in old['instances']:
    if r['split'] == 'dev':
        rows.append(dict(r, seeds=[1729, 65537]))

# Balance observable strata alone. Never consult solutions or solver output for sampling.
bins = [[] for _ in range(4)]
for p in sorted(Path('target/data').glob('X-*.vrp')):
    size = int(p.stem.split('-')[1][1:])-1
    if p.stem in excluded or not 100 <= size <= 501:
        continue
    (depot, *xy), q, cap = parse(p)
    nn = sum(min(math.dist(x,y) for j,y in enumerate(xy) if i!=j)
             for i,x in enumerate(xy))/(500*math.sqrt(size))
    stops = size*cap/sum(q)
    load = sum(q)/cap
    slack = 1-load/math.ceil(load)
    row = dict(id=p.stem, customers=size, split='holdout2', seeds=[32452843,49979687,67867967],
               depot={(500,500):'central',(0,0):'corner'}.get(depot,'other'),
               nn_ratio=round(nn,3), layout='clustered/mixed' if nn<0.90 else 'dispersed',
               stops_at_capacity=round(stops,3), slack_at_load_bound=round(slack,6),
               packing='tight' if slack<0.01 else 'moderate' if slack<0.03 else 'loose',
               length='short' if stops<7 else 'medium' if stops<14 else 'long')
    bins[min(size//100-1,3)].append(row)

rng=random.Random(2801)
def imbalance(sample):
    return sum((sum(r[k]==v for r in sample)-20/n)**2 for k,n in
               [('depot',3),('layout',2),('packing',3),('length',3)]
               for v in {item[k] for group in bins for item in group})

sample=min(([r for group in bins for r in rng.sample(group,5)] for _ in range(8000)),key=imbalance)
for k in ('depot','layout','packing','length'):
    print(k,Counter(r[k] for r in sample))
index=Path('target/index.html').read_text()
for r in sample:
    for ext in ('vrp','sol'):
        name=r['id']+'.'+ext
        file=Path('target/data')/name
        r[ext+'_sha256']=sha(file)
        r[ext+'_url']=rows[0][ext+'_url']
        shutil.copyfile(file,Path('data')/name)
    r['bks']=reference(Path('data')/(r['id']+'.sol'))
    cells=re.findall(r'\$([0-9{},]+)\$',index.split(r['id'],1)[1].split('</tr>',1)[0])
    require(int(re.sub(r'\D','',cells[3]))==r['bks'],'index mismatch')
    validate(r)
require(len({r['id'] for r in sample}-excluded)==20 and len(rows)==12,'overlap')
with open('wave2.json','x') as f:
    json.dump(dict(old,instances=rows+sample),f,indent=2);f.write('\n')
