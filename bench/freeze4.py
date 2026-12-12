"""One-time freeze from SINTEF's 100-customer table and official backup zip."""
import html, json, re, zipfile
from tw_verify import Path, parse, require, sha, tests

tests()
panel = {'dev': ([2,7], [937, 65539]), 'holdout': ([3,4,6], [75679, 91367, 121001])}
root = Path('solomon');root.mkdir(exist_ok=True)
web = Path('target/tw/index.html');archive = Path('target/tw/solomon.zip')
table = {}
for tr in re.findall(r'<tr\b[^>]*>(.*?)</tr>',web.read_text(),re.S|re.I):
    cells = [html.unescape(re.sub('<[^>]+>', '', c)).strip() for c in re.findall(r'<td\b[^>]*>(.*?)</td>',tr,re.S|re.I)]
    if len(cells)>=3 and re.fullmatch(r'(?:rc|r|c)[12]\d\d', cells[0], re.I):
        table[cells[0].upper()] = cells[1:3]
rows=[]
with zipfile.ZipFile(archive) as z:
    members={Path(p).name.lower():p for p in z.namelist()}
    for family in ('C1','C2','R1','R2','RC1','RC2'):
        for split,(suffixes,seeds) in panel.items():
            for suffix in suffixes:
                name=f'{family}{suffix:02d}'; f,d=table[name]
                require(re.fullmatch(r'\d+\.\d{2}',d), 'ambiguous distance')
                path=root/(name+'.txt');member=members[path.name.lower()];path.write_bytes(z.read(member))
                fleet,cap,_=parse(path);require(0<int(f)<=fleet and float(d)>0,'reference')
                rows.append(dict(id=name,family=family,split=split,seeds=seeds,member=member,
                                 sha256=sha(path),vehicles=int(f),distance=float(d)))
require(len({r['id'] for r in rows})==30,'overlap')
doc=dict(retrieved_utc='2026-12-12',overview='https://www.sintef.no/projectweb/top/vrptw/solomon-benchmark/',
         source='https://www.sintef.no/projectweb/top/vrptw/100-customers/',table_sha256=sha(web),
         zip_url='https://www.sintef.no/globalassets/project/top/vrptw/solomon/solomon-100.zip',zip_sha256=sha(archive),
         rule='Family suffixes 02,07 dev; 03,04,06 holdout. Other instances unused.',
         objective='V + D/(D+R), panel totals, R repeats published distance once per trial',
         distance='unrounded Euclidean binary64 for distance and travel time; service-start deadlines, depot close',
         tolerance=1e-9,limit_ms=1000,example=['RC103',75679],instances=rows)
with open('wave4.json','x') as f:json.dump(doc,f,indent=2);f.write('\n')
