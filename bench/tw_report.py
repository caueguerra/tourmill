"""Offline reproduction. Never imports or executes the final evaluator."""
import json, random, statistics as st
from tw_verify import Path, sha, load, require, verify


def interval(values):
    rng=random.Random(4151)
    samples=sorted(sum(rng.choices(values,k=len(values)))/len(values) for _ in range(10000))
    return [samples[249],samples[9749]]


def render(out,row,a,b):
    _,_,nodes=load(row)
    def svg(name,w,h,lines):
        (out/name).write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="sans-serif" fill="#162c43"><rect width="100%" height="100%" fill="white"/>'+ '\n'.join(lines)+'</svg>\n')
    def color(i):return f'hsl({(i*137+210)%360},68%,40%)'
    scale=470/max(max(v[:2]) for v in nodes)
    lines=[]
    for offset,name,t in [(24,'Baseline',a),(564,'Champion',b)]:
        lines.append(f'<text x="{offset}" y="26" font-size="15">{row["id"]} · {name} · {t["vehicles"]} trucks · {t["distance"]:.2f}</text>')
        points=[(offset+x*scale,520-y*scale) for x,y,*_ in nodes]
        for i,r in enumerate(t['routes']):
            coords=' '.join('%g,%g'%points[v] for v in r)
            lines.append(f'<polyline points="{coords}" fill="none" stroke="{color(i)}" stroke-width="1.6"><title>Truck {i+1}: {r}</title></polyline>')
        for i,(x,y) in enumerate(points):lines.append(f'<circle cx="{x}" cy="{y}" r="{2 if i else 6}"><title>{i}</title></circle>')
    svg('routes.svg',1080,550,lines)
    origin,close=nodes[0][3:5];scale=940/(close-origin)
    x=lambda time:96+(time-origin)*scale
    lines=[f'<text x="20" y="25" font-size="17">{row["id"]} · champion · seed {b["seed"]} · depot {origin}–{close}</text>',
           '<text x="20" y="48" font-size="13">Blue travel · amber waiting · green service · purple lines: allowed service start windows · hover for stop times</text>']
    for i,events in enumerate(b['schedules']):
        y=90+i*78;clock=origin
        lines.append(f'<text x="10" y="{y+12}">Truck {i+1}</text>')
        for j,e in enumerate(events):
            v=e['stop'];a,c=nodes[v][3:5]
            tip=f'Stop {v}: arrive {e["arrival"]:.3f}, start {e["start"]:.3f} in [{a},{c}], leave {e["depart"]:.3f}'
            for end,col in [(e['arrival'],'#367cbd'),(e['start'],'#edb348'),(e['depart'],'#119469')]:
                lines.append(f'<rect x="{x(clock)}" y="{y}" width="{max(0,x(end)-x(clock))}" height="16" fill="{col}"><title>{tip}</title></rect>');clock=end
            if v:
                level=y+23+(j%8)*5
                lines.append(f'<path d="M{x(a)} {level}H{x(c)}" stroke="#8c6db3" stroke-width="2"><title>{tip}</title></path><circle cx="{x(e["start"])}" cy="{level}" r="2.5"><title>{tip}</title></circle>')
    for tick in range(11):
        t=origin+(close-origin)*tick/10
        lines.append(f'<text x="{x(t)}" y="73" font-size="11">{t:g}</text>')
    svg('timeline.svg',1090,100+78*b['vehicles'],lines)


def report(out, supplement=None):
    meta=json.loads((out/'meta.json').read_text());require(meta['manifest']==sha(Path('wave4.json')),'manifest drift')
    doc=json.loads(Path('wave4.json').read_text());rows=[r for r in doc['instances'] if r['split']=='holdout']
    inputs={r['id']:load(r) for r in rows};methods=['baseline','champion']+(['pyvrp'] if meta['peer'] else [])
    paths = [out]
    if supplement is not None:
        require(not meta['peer'], 'original evaluation already includes peer')
        paths.append(supplement)
        methods.append('pyvrp')
    pairs=[(r['id'],s) for r in rows for s in r['seeds']]
    expected={(i,s,m) for i,s in pairs for m in methods}
    issued=[tuple(x) for path in paths for x in map(json.loads,(path/'issued.jsonl').read_text().splitlines())]
    require(len(set(issued))==len(issued) and set(issued)<=expected,'issuance error')
    seen=set();valid={};errors=[]
    for r in (json.loads(line) for path in paths for line in (path/'raw.jsonl').read_text().splitlines()):
        k=r['id'],r['seed'],r['method'];require(k in issued and k not in seen,'orphan/duplicate');seen.add(k)
        if 'error' in r:errors.append([*k,r['error']]);continue
        check=verify(inputs[k[0]],r['routes']);require(all(r[f]==v for f,v in check.items()) and 0<r['ms']<1000,'archived result mismatch')
        valid[k]=r
    for k in sorted(expected-seen):errors.append([*k,'missing result' if k in issued else 'unissued'])
    summary=dict(methods={},comparisons={},errors=errors,maps=[])
    for m in methods:
        panel=[valid[i,s,m] for i,s in pairs if (i,s,m) in valid]
        info=dict(valid=len(panel),expected=len(pairs))
        if len(panel)==len(pairs):
            matched=[100*(valid[r['id'],s,m]['distance']/r['distance']-1) for r in rows for s in r['seeds'] if valid[r['id'],s,m]['vehicles']==r['vehicles']]
            info.update(total_vehicles=sum(t['vehicles'] for t in panel),mean_vehicles=st.mean(t['vehicles'] for t in panel),
                        matches=len(matched),matched_gap_pct=st.mean(matched) if matched else None,
                        mean_ms=st.mean(t['ms'] for t in panel),max_ms=max(t['ms'] for t in panel),
                        first_ms=None if m=='pyvrp' else st.mean(t['first_ms'] for t in panel))
        summary['methods'][m]=info
    for m in methods:
        if m=='champion':continue
        totals=[0,0,0];gains=[];dist=[];cluster=[]
        for row in rows:
            ident=row['id'];diff=[];eq=[];wtl=[0,0,0];fleets=[]
            for seed in row['seeds']:
                a=valid.get((ident,seed,m));b=valid.get((ident,seed,'champion'))
                if not a or not b:continue
                v=a['vehicles']-b['vehicles'];d=a['distance']-b['distance'];diff.append(v);fleets.append([a['vehicles'],b['vehicles']])
                if v==0:eq.append(d)
                sign=v if v else (d if abs(d)>1e-9 else 0)
                wtl[0 if sign>0 else 2 if sign<0 else 1]+=1
            totals=[x+y for x,y in zip(totals,wtl)];gains.extend(diff);dist.extend(eq)
            if len(diff)==3:cluster.append(st.mean(diff))
            summary['maps'].append(dict(id=ident,control=m,wtl=wtl,fleets=fleets,missing=3-len(diff),vehicle_savings=diff,equal_fleet_distance_savings=eq))
        info=dict(pairs=len(gains),wtl=totals,equal_fleet_n=len(dist))
        if len(cluster)==18:
            info.update(saved=sum(gains),mean_saved=st.mean(gains),ci95=interval(cluster),equal_fleet_mean_saved=st.mean(dist) if dist else None)
            groups=[r['equal_fleet_distance_savings'] for r in summary['maps'] if r['control']==m]
            rng=random.Random(4161);boots=[]
            for _ in range(10000):
                vals=[x for g in rng.choices(groups,k=18) for x in g]
                if vals:boots.append(st.mean(vals))
            if boots:boots.sort();info['distance_ci95']=[boots[int(len(boots)*q)] for q in (.025,.975)]
        summary['comparisons'][m]=info
    if supplement is not None:
        (supplement/'summary.json').write_text(json.dumps(summary, indent=2)+'\n')
        return summary
    (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    i,s=doc['example']
    if (i,s,'baseline') in valid and (i,s,'champion') in valid:render(out,next(r for r in rows if r['id']==i),valid[i,s,'baseline'],valid[i,s,'champion'])
    text=['# Solomon 100 · Wave 4','', '18 sealed maps, three paired seeds per map. Vehicles first; distance only breaks fleet ties. Absolute 1e-9 tolerance for schedules and display ties. Incomplete methods receive no aggregate score.','',
          '| Method | Valid | Vehicles | BKS fleet matches | Matched gap % | Mean / max ms |','|---|---:|---:|---:|---:|---:|']
    for m,x in summary['methods'].items():
        vals=f"{x['total_vehicles']} | {x['matches']} | {x['matched_gap_pct']} | {x['mean_ms']:.3f} / {x['max_ms']:.3f}" if 'total_vehicles' in x else '— | — | — | —'
        text.append(f"| {m} | {x['valid']}/54 | {vals} |")
    text+=['','Comparator minus champion. Bootstrap percentile intervals resample 18 maps, retaining all seeds (10,000 samples). Distance differences are conditional on equal vehicle counts.','']
    for m,x in summary['comparisons'].items():text.append(f'- {m}: {json.dumps(x)}')
    text+=['','| Map | Control | Champion W/T/L | Missing | Vehicles saved by seed |','|---|---|---|---:|---|']
    for r in summary['maps']:text.append(f"| {r['id']} | {r['control']} | {r['wtl']} | {r['missing']} | {r['vehicle_savings']} |")
    text+=['',f'{len(errors)} missing/rejected records; see [summary](summary.json). [Routes](routes.svg) · [Timeline](timeline.svg) · [Raw schedules](raw.jsonl).',
           '', 'PyVRP 0.14.1 uses distances and times scaled by 10^6, a fixed cost exceeding the fleet times depot horizon, and a 950 ms stop request. This integer approximation is not the SINTEF double objective. Only independently replayed results count. If the development probe failed, no comparator is ranked.',
           '', 'Offline audit: `python3 bench/tw_report.py` from the repository root verifies saved schedules, hashes and timing, and rebuilds the summaries. Never repeat an issued trial. See [protocol](../../.auto/prompt.md) for recovery.']
    (out/'README.md').write_text('\n'.join(text)+'\n')

if __name__=='__main__':report(Path('report/wave4'))
