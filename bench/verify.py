"""Independent X-set reader and verifier. IDs in a solution are zero based."""
import hashlib
import math
import re
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def parse(p):
    header, rest = p.read_text().split('NODE_COORD_SECTION')
    xy, rest = rest.split('DEMAND_SECTION')
    qty, end = rest.split('DEPOT_SECTION')
    h = dict(tuple(x.strip() for x in line.split(':', 1)) for line in header.splitlines() if line.strip())
    require(h['NAME'] == p.stem and h['TYPE'] == 'CVRP' and h['EDGE_WEIGHT_TYPE'] == 'EUC_2D'
            and end.split() == ['1','-1','EOF'], 'unsupported instance')
    n, cap = int(h['DIMENSION']), int(h['CAPACITY'])
    def rows(text, width):
        data = [tuple(map(int, row.split())) for row in text.strip().splitlines()]
        require(len(data) == n and all(len(r)==width and r[0]==i+1 for i,r in enumerate(data)), 'IDs')
        return [r[1:] for r in data]
    demand = [v for v, in rows(qty, 2)]
    require(demand[0]==0 and all(0 < v <= cap for v in demand[1:]), 'demand')
    return rows(xy, 3), demand, cap


def verify(problem, routes):
    xy, demand, cap = problem
    seen = set()
    cost = 0
    for r in routes:
        require(len(r)>=3 and r[0]==r[-1]==0, 'depot')
        load = 0
        for i in r[1:-1]:
            require(type(i) is int and 0<i<len(xy) and i not in seen, 'invalid or repeated ID')
            seen.add(i)
            load += demand[i]
        require(load<=cap, 'capacity')
        for i,j in zip(r,r[1:]):
            x,y = xy[i]; u,v = xy[j]
            cost += (math.isqrt(4*((x-u)**2+(y-v)**2))+1)//2
    require(len(seen)==len(xy)-1, 'missing customer')
    return cost


def reference(p):
    *lines, last = p.read_text().strip().splitlines()
    routes = []
    for i,line in enumerate(lines,1):
        label, stops = line.split(':')
        require(label.strip()==f'Route #{i}', 'route label')
        routes.append([0,*map(int,stops.split()),0])
    cost = int(re.fullmatch(r'Cost\s+(\d+)(?:\.0+)?',last.strip()).group(1))
    require(verify(parse(p.with_suffix('.vrp')),routes)==cost, f'{p}: BKS mismatch')
    return cost


def validate(row):
    base = Path('data') / row['id']
    for ext in ('vrp','sol'):
        require(sha(base.with_suffix('.'+ext))==row[ext+'_sha256'], 'file changed')
    require(reference(base.with_suffix('.sol'))==row['bks'], 'reference changed')
    return parse(base.with_suffix('.vrp'))


if __name__ == '__main__':
    import json
    for row in json.loads(Path('manifest.json').read_text())['instances']:
        if row['split']=='dev':
            validate(row)
    problem = ([(0,0),(1,1),(2,2)],[0,3,3],5)
    require(verify(problem,[[0,1,0],[0,2,0]])==8,'rounding')
    for bad in ([], [[0,1,2,0]], [[0,1,0]], [[0,1,0],[0,1,0]], [[0,-1,0]],
                [[0,3,0]], [[1,1,0],[0,2,0]], [[0,1,0],[0,2,1]], [[0,1,0,2,0]]):
        try:
            verify(problem,bad)
        except ValueError:
            continue
        raise AssertionError(bad)
