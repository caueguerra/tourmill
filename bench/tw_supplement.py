"""Post-freeze PyVRP-only evaluation. No path in this script runs Tourmill."""
import argparse
import fcntl
import json
import os
from pathlib import Path

from tw_measure import dev, key, manifest, run
from tw_report import report
from tw_verify import load, require, sha, verify

BASE = Path('report/wave4')
OUT = BASE / 'pyvrp'


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def provenance():
    files = [Path('wave4.json'), BASE/'meta.json', BASE/'issued.jsonl', BASE/'raw.jsonl',
             OUT/'development.jsonl', Path('bench/tw_peer.py'), Path('bench/tw_measure.py'),
             Path('bench/tw_verify.py'), Path('bench/tw_supplement.py')]
    return dict(method='pyvrp', version='0.14.1', scale=1_000_000, stop_ms=950,
                hashes={str(p): sha(p) for p in files})


def check_development():
    trials = read_lines(OUT/'development.jsonl')
    expected = [(r['id'], seed) for r in dev for seed in r['seeds']]
    require([key(t) for t in trials] == expected, 'incomplete development qualification')
    for t in trials:
        require('error' not in t and 0 < t['ms'] < 1000, 'failed development probe')
        row = next(r for r in dev if r['id'] == t['id'])
        checked = verify(load(row), t['routes'])
        require(all(t[k] == v for k, v in checked.items()), 'development replay failed')


def append(file, data):
    print(json.dumps(data, separators=(',', ':')), file=file, flush=True)
    os.fsync(file.fileno())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['start', 'continue-unissued', 'audit'],
                        nargs='?', default='audit')
    mode = parser.parse_args().mode
    # Serialize with any original evaluator as well as other supplemental runs.
    with (BASE/'lock').open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check_development()
        rows = [r for r in manifest['instances'] if r['split'] == 'holdout']
        pairs = [(r['id'], s) for r in rows for s in r['seeds']]
        original = [tuple(x) for x in read_lines(BASE/'issued.jsonl')]
        require(len(original) == 108 and set(original) == {
            (i, s, m) for i, s in pairs for m in ('baseline', 'champion')
        }, 'unexpected original issuance or peer already run')
        order = [(i, s, 'pyvrp') for i, s in pairs]
        meta, journal, raw = (OUT / p for p in ('meta.json', 'issued.jsonl', 'raw.jsonl'))
        if mode == 'start':
            require(not any(p.exists() for p in (meta, journal, raw)), 'already started')
            with meta.open('x') as f:
                append(f, provenance())
            journal.touch(exist_ok=False)
            raw.touch(exist_ok=False)
        require(json.loads(meta.read_text()) == provenance(), 'frozen inputs or adapter changed')
        issued = [tuple(x) for x in read_lines(journal)]
        require(issued == order[:len(issued)], 'invalid issuance order')
        seen = [(r['id'], r['seed'], r['method']) for r in read_lines(raw)]
        require(len(set(seen)) == len(seen) and set(seen) <= set(issued), 'invalid results')
        if mode != 'audit':
            with journal.open('a') as gate, raw.open('a') as output:
                for ident, seed, method in order[len(issued):]:
                    row = next(r for r in rows if r['id'] == ident)
                    append(gate, [ident, seed, method])
                    try:
                        t = run('pyvrp', row, seed)
                    except Exception as exc:
                        t = dict(id=ident, seed=seed, error=repr(exc))
                    append(output, dict(method=method, **t))
                    print(ident, seed, t.get('error', 'verified'), flush=True)
        result = report(BASE, OUT)
        print(result['methods'], result['comparisons'], result['errors'])


if __name__ == '__main__':
    main()
