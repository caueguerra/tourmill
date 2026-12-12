"""Offline OSM road table builder; run from repository root. ODbL 1.0."""
import collections
import hashlib
import heapq
import json
import math
import os
import random
import re
import resource
import subprocess
import time
from pathlib import Path

import numpy as np
import osmium
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree

CACHE=Path('target/road')
OUT=Path('bench/road/data')
# Area centre (longitude, latitude), sampling radius, dated Geofabrik extract.
AREAS={
 'dc':(-77.026,38.903,5.0,'north-america/us/district-of-columbia'),
 'bremen':(8.802,53.075,6.0,'europe/germany/bremen'),
 'luxembourg':(6.13,49.61,5.5,'europe/luxembourg'),
 'vaduz':(9.522,47.15,6.5,'europe/liechtenstein'),
}
SPEED={'motorway':85,'trunk':65,'primary':45,'secondary':40,'tertiary':35,
       'unclassified':30,'residential':25,'living_street':10,'service':15}
PROFILE={**SPEED,**{k+'_link':min(35,v) for k,v in SPEED.items() if v>=35}}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def speed(tags,kind,direction):
    limit=tags.get('maxspeed:'+direction,tags.get('maxspeed',''))
    match=re.fullmatch(r'(\d+(?:\.\d+)?)\s*(mph|km/h|kph)?',limit.lower())
    value=PROFILE[kind]
    if match and float(match[1])>0:
        value=min(value,float(match[1])*(1.609344 if match[2]=='mph' else 1))
    return value


def meters(a,b):
    x,y=map(math.radians,a);u,v=map(math.radians,b)
    h=math.sin((y-v)/2)**2+math.cos(y)*math.cos(v)*math.sin((x-u)/2)**2
    return 12742000*math.asin(math.sqrt(h))


class Roads(osmium.SimpleHandler):
    def __init__(self,center,radius):
        super().__init__();self.center=center;self.radius=radius
        self.xy={};self.edges={};self.bad=0

    def way(self,w):
        t=w.tags;kind=t.get('highway')
        if kind not in PROFILE or t.get('area')=='yes' or t.get('service') in ('driveway','parking_aisle','emergency_access'):return
        if t.get('motorcar',t.get('motor_vehicle',t.get('vehicle',t.get('access','yes')))) not in ('yes','permissive','designated','destination'):return
        one=t.get('oneway','yes' if kind=='motorway' or t.get('junction')=='roundabout' else 'no')
        if one not in ('yes','true','1','-1','no','false','0'):return
        forward=speed(t,kind,'forward');backward=speed(t,kind,'backward')
        last=None
        for nd in w.nodes:
            if not nd.location.valid():self.bad+=1;last=None;continue
            pt=(nd.lon,nd.lat)
            if meters(pt,self.center)>self.radius: last=None;continue
            self.xy[nd.ref]=pt
            if last is not None and last!=nd.ref:
                mm=round(meters(self.xy[last],pt)*1000)
                if mm>0:
                    def add(a,b,v):
                        pair=(max(1,round(mm*3.6/v)),mm)
                        self.edges[a,b]=min(pair,self.edges.get((a,b),pair))
                    if one!='-1':add(last,nd.ref,forward)
                    if one not in ('yes','true','1'):add(nd.ref,last,backward)
            last=nd.ref


def independent(graph,start,end):
    dist={start:0};queue=[(0,start)]
    while queue:
        cost,u=heapq.heappop(queue)
        if u==end:return cost
        if cost!=dist[u]:continue
        for v,w in graph[u]:
            if cost+w<dist.get(v,math.inf):dist[v]=cost+w;heapq.heappush(queue,(cost+w,v))
    return None


def snap(tree,point,limit=125):
    error,idx=tree.query(point)
    return None if error>limit else int(idx)


def build(name,area):
    t0=time.monotonic();lon,lat,r,path=area;stem=path.split('/')[-1]
    file=CACHE/'pbf'/(stem+'.osm.pbf');url=f'https://download.geofabrik.de/{path}/{stem}-261211.osm.pbf'
    if not file.exists():subprocess.run(['curl','-fsSL','--retry','2',url,'-o',str(file)],check=True)
    roads=Roads((lon,lat),1000*(r+4));roads.apply_file(str(file),locations=True,idx='flex_mem')
    ids=sorted(roads.xy);index={oid:i for i,oid in enumerate(ids)}
    edges={(index[u],index[v]):w for (u,v),w in roads.edges.items()};n=len(ids)
    a,b=zip(*edges);graph=csr_matrix(([w[0] for w in edges.values()],(a,b)),shape=(n,n),dtype=float)
    _,cc=connected_components(graph,directed=True,connection='strong');component=np.argmax(np.bincount(cc))
    valid=np.flatnonzero(cc==component);scale=111195*math.cos(math.radians(lat))
    coords=np.array([roads.xy[i] for i in ids]);tree=cKDTree((coords[valid]-[lon,lat])*[scale,111195])
    rng=random.Random(5337);chosen=[];miss=0;dups=0
    for attempt in range(50000):
        radius=0 if attempt==0 else 1000*r*math.sqrt(rng.random());theta=rng.random()*math.tau
        point=[math.cos(theta)*radius,math.sin(theta)*radius]
        hit=snap(tree,point)
        if hit is None:miss+=1;continue
        k=int(valid[hit]);
        if k in chosen:dups+=1;continue
        chosen.append(k)
        if len(chosen)==192:break
    if len(chosen)<192:raise ValueError('too few snapped vertices')
    # Trace the exact fastest path, not an independently shortest-distance path.
    times=[];lengths=[];paths=[];checks=[];adj=collections.defaultdict(list)
    for (u,v),(ms,_) in edges.items():adj[u].append((v,ms))
    for i,src in enumerate(chosen):
        ds,pred=dijkstra(graph,directed=True,indices=src,return_predecessors=True)
        tr=[];lr=[];pr=[]
        for j,dst in enumerate(chosen):
            if not np.isfinite(ds[dst]):raise ValueError('unreachable selected point')
            u=dst;chain=[];ms=mm=0
            while u!=src:
                v=int(pred[u]);dt,dm=edges[v,u];ms+=dt;mm+=dm;chain.append([u,dt]);u=v
            if ms!=ds[dst] or (i!=j and min(ms,mm)<=0):raise ValueError('path mismatch')
            if i<4 and j==191-i:
                if independent(adj,src,dst)!=ms:raise ValueError('reference shortest path mismatch')
                checks.append([i,j,ms,mm])
            tr.append(ms);lr.append(mm);pr.append(chain[::-1])
        paths.append(pr);times.append(tr);lengths.append(lr)
    assert any(times[i][j]!=times[j][i] for i in range(192) for j in range(i))
    table=dict(xy=coords[chosen].tolist(),nodes=[ids[k] for k in chosen],ms=times,mm=lengths)
    dest=OUT/(name+'.json');dest.write_text(json.dumps(table,separators=(',',':'))+'\n')
    geometry=CACHE/(name+'.paths.json');geometry.write_text(json.dumps(dict(vertices=coords.tolist(),paths=paths),separators=(',',':')))
    info=dict(url=url,extract_sha256=sha(file),table_sha256=sha(dest),paths_sha256=sha(geometry),
              vertices=n,arcs=len(edges),outside_component=n-len(valid),snap_failures=miss,duplicate_snaps=dups,
              missing_refs=roads.bad,checked_pairs=checks,center=[lon,lat],radius_km=r,
              asymmetric=sum(times[i][j]!=times[j][i] for i in range(192) for j in range(i)))
    print(name,info,flush=True);return info


if __name__=='__main__':
    OUT.mkdir(parents=True,exist_ok=True);(CACHE/'pbf').mkdir(parents=True,exist_ok=True)
    t=time.monotonic();info={n:build(n,a) for n,a in AREAS.items()}
    print('elapsed seconds',time.monotonic()-t,'peak RSS (Darwin bytes)',resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    (OUT/'sources.json').write_text(json.dumps(info,indent=2,default=int)+'\n')
