"""One-time freeze from official set 17 archives, before any solver measurements."""
import datetime
import json
import math
import re
import shutil
from verify import Path, parse, reference, require, sha

splits = {'dev':[101,153,190,219,256,275,317,322,367,420,449,480],
          'holdout':[106,139,148,214,242,284,313,351,359,401,411,439]}
base = 'https://galgos.inf.puc-rio.br/cvrplib/en/'
out = dict(retrieved=datetime.datetime.now(datetime.timezone.utc).date().isoformat(),
           rules=base+'cvrp', fleet='free', distance='EUC_2D', budget_ms=1000,
           instances=[])
index = Path('target/index.html').read_text()
Path('data').mkdir(exist_ok=True)
for split, ids in splits.items():
    for n in ids:
        p, = Path('target/data').glob(f'X-n{n}-*.vrp')
        coords, demand, cap = parse(p)
        depot, *xy = coords
        nn = sum(min(math.dist(x,y) for j,y in enumerate(xy) if i!=j) for i,x in enumerate(xy))/(500*math.sqrt(n-1))
        row = dict(id=p.stem, split=split, customers=n-1,
                   seeds=[1729] if split=='dev' else [104729,130363,155921],
                   depot={(500,500):'central',(0,0):'corner'}.get(depot,'other'),
                   nn_ratio=round(nn,3), layout='clustered/mixed' if nn<0.9 else 'dispersed',
                   stops_at_capacity=round(cap*(n-1)/sum(demand),2))
        for ext,suffix in [('vrp',''),('sol','-bks')]:
            file = p.with_suffix('.'+ext)
            row[ext+'_url'] = base+'download/instance-set'+suffix+'/17'
            row[ext+'_sha256'] = sha(file)
            shutil.copyfile(file,Path('data')/file.name)
        row['bks'] = reference(p.with_suffix('.sol'))
        costs = re.findall(r'\$([0-9{},]+)\$',index.split(p.stem,1)[1].split('</tr>',1)[0])
        require(int(re.sub(r'\D','',costs[3]))==row['bks'],p.stem+' index mismatch')
        out['instances'].append(row)
require(len({r['id'] for r in out['instances']})==24,'split overlap')
with open('manifest.json','x') as f:
    json.dump(out,f,indent=2); f.write('\n')
