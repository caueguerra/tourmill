"""Once-only Wave 3 freeze. Use largest remaining size stratum in full."""
import json, math, re, shutil
from verify import Path, parse, reference, require, sha, validate

prior = [json.loads(Path(f).read_text()) for f in ('manifest.json','wave2.json')]
used = {r['id'] for doc in prior for r in doc['instances']}
dev = [r for r in prior[-1]['instances'] if r['split']=='dev']
# 8/8/4 by size; include all unused clustered and all remaining >=300 customer cases.
ids = [110,134,143,162,176,181,186,195,200,204,223,233,237,266,270,289,308,344,384,393]
rows=[]
index=Path('target/index.html').read_text()
for n in ids:
    p,=Path('target/data').glob(f'X-n{n}-*.vrp')
    require(p.stem not in used,'spent')
    (depot,*xy),q,cap=parse(p)
    nn=sum(min(math.dist(x,y) for j,y in enumerate(xy) if i!=j) for i,x in enumerate(xy))/(500*math.sqrt(n-1))
    row=dict(id=p.stem,customers=n-1,split='holdout3',seeds=[86028121,104395303,122949829],
             stops_at_capacity=round((n-1)*cap/sum(q),3),depot=depot,nn_ratio=round(nn,3),
             slack_at_load_bound=1-sum(q)/(cap*math.ceil(sum(q)/cap)))
    for ext in ('vrp','sol'):
        src=p.with_suffix('.'+ext)
        shutil.copyfile(src,Path('data')/src.name)
        row[ext+'_sha256']=sha(src);row[ext+'_url']=dev[0][ext+'_url']
    row['bks']=reference(p.with_suffix('.sol'))
    cells=re.findall(r'\$([0-9{},]+)\$',index.split(p.stem,1)[1].split('</tr>',1)[0])
    require(int(re.sub(r'\D','',cells[3]))==row['bks'],'index mismatch')
    validate(row);rows.append(row)
require(len({r['id'] for r in rows})==20 and len(dev)==12,'split size')
with open('wave3.json','x') as f:
    doc=dict(prior[0],instances=dev+rows,budgets_ms=[50,100,250,500,1000]); del doc['budget_ms']
    json.dump(doc,f,indent=2);f.write('\n')
