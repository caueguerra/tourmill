"""Audit archived Wave 2 evidence without executing or selecting any solver."""
import json
import math
import random
import statistics as st
from pathlib import Path
from xml.etree import ElementTree
from verify import require, validate, verify

out = Path('report/wave2')
summary = json.loads((out / 'summary.json').read_text())
rows = [r for r in json.loads(Path('wave2.json').read_text())['instances'] if r['split'] == 'holdout2']
spent = {r['id'] for r in json.loads(Path('manifest.json').read_text())['instances']}
problems = {r['id']: validate(r) for r in rows}
require(not (set(problems) & spent) and len(problems) == len(rows) == 20, 'split')
require(not summary['errors'], 'failed runs')
names = ['wave1', 'wave2', 'pyvrp']
expected = {(r['id'], s, name) for r in rows for s in r['seeds'] for name in names}
require(len(expected) == 180, 'seed count')
raw = {}
for line in (out / 'raw.jsonl').read_text().splitlines():
    trial = json.loads(line)
    k = trial['id'], trial['seed'], trial['solver']
    require(k in expected and 0 < trial['ms'] < 1000, f'duplicate/unexpected/late: {k}')
    expected.remove(k)
    cost = verify(problems[k[0]], trial['routes'])
    bks = next(r['bks'] for r in rows if r['id'] == k[0])
    require(cost == trial['cost'] and bks == trial['bks'], f'cost mismatch: {k}')
    require(math.isclose(100 * (cost - bks) / bks, trial['gap'], abs_tol=1e-10), f'gap: {k}')
    raw[k] = trial
require(not expected, 'missing trials')


def close(a, b):
    require(math.isclose(a, b, abs_tol=1e-10), f'{a} != {b}')


def interval(values, archived):
    rng = random.Random(1977)
    samples = sorted(st.mean(rng.choices(values, k=20)) for _ in range(10000))
    close(samples[249], archived[0])
    close(samples[9749], archived[1])


def tally(ds):
    return [sum(x > 0 for x in ds), ds.count(0), sum(x < 0 for x in ds)]


require(len(summary['maps']) == 20, 'map count')
for name in names:
    trials = [raw[r['id'], s, name] for r in rows for s in r['seeds']]
    gaps = [t['gap'] for t in trials]
    times = [t['ms'] for t in trials]
    means = [st.mean(gaps[i:i+3]) for i in range(0, 60, 3)]
    stats = summary['solvers'][name]
    for key, value in [('mean',st.mean(gaps)), ('median',st.median(gaps)), ('worst',max(gaps)),
                       ('mean_ms',st.mean(times)), ('max_ms',max(times)),
                       ('seed_variance',st.mean(st.variance(gaps[i:i+3]) for i in range(0,60,3)))]:
        close(value, stats[key])
    interval(means, stats['ci95'])
    for r, m, avg in zip(rows, summary['maps'], means):
        require(r['id'] == m['id'], 'map order')
        close(m['means'][name], avg)
    if name == 'wave2':
        continue
    gains = [t['gap'] - raw[t['id'], t['seed'], 'wave2']['gap'] for t in trials]
    per_map = [st.mean(gains[i:i+3]) for i in range(0,60,3)]
    comp = summary['comparisons'][name]
    require(tally(gains) == comp['pairs'] and tally(per_map) == comp['maps'], 'W/T/L')
    close(st.mean(gains), comp['gain'])
    interval(per_map, comp['ci95'])
    for i,m in enumerate(summary['maps']):
        require(tally(gains[i*3:i*3+3]) == m[name], 'map W/T/L')
for r in rows:
    ElementTree.parse(out / (r['id'] + '.svg'))
print('Validated all 180 results, references, paired statistics and 20 SVGs. No solver runs.')
