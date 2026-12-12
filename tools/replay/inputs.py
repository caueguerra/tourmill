"""Strict v1 bundle reader. Never include a cell's contents in diagnostics."""
import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
MIN = 60_000
KM = 1_000_000
DEPOT = 'DEPOT'
FIELDS = {
    'orders': 'day,id,known_min,release_min,open_min,due_min,qty,service_min',
    'fleet': 'day,van,initial_manifest',
    'events': 'day,at_min,event,id',
    'arcs': 'day,origin,dest,time_ms,distance_mm',
    'assignments': 'day,id,at_min,action,van,sequence',
    'quotes': 'day,id,known_min,expires_min,eligible,eta_min,fee,cancel_fee',
    'outcomes': 'day,id,status,service_start_ms,van',
    'invoices': 'day,id,fee,cancel_fee',
    'activity': 'day,van,distance_mm,duty_ms',
    'controls': 'day,completed,canceled,unserved,external_spend,changes',
}
RATES = {'per_km', 'per_hour', 'overtime_hour', 'unserved', 'late', 'change'}
SCENARIOS = ('low', 'base', 'high')


class Invalid(ValueError):
    pass


def check(ok, where, reason):
    if not ok:
        raise Invalid(f'{where}: {reason}')


def token(value, where):
    check(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,39}', value) and value != DEPOT,
          where, 'expected pseudonymous ID, not depot')
    return value


def uint(value, where, maximum=10**12, minimum=0):
    check(re.fullmatch('[0-9]{1,15}', value) and minimum <= int(value) <= maximum,
          where, f'expected integer {minimum}..{maximum}')
    return int(value)


def parse_config(raw, *, fleet=False):
    def unique(pairs):
        check(len(dict(pairs)) == len(pairs), 'config.json', 'duplicate field')
        return dict(pairs)
    try:
        cfg = json.loads(raw, object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, Invalid):
            raise
        raise Invalid('config.json: invalid JSON') from None
    if fleet:
        import terms
        terms.validate_config(cfg)
        return cfg
    fixed = dict(version='replay-v1', timezone='UTC', currency='USD', time_unit='ms', distance_unit='mm')
    limits = dict(start_utc_min=(0, 1439), shift_min=(1, 1440), capacity=(1, 10000),
                  reload_min=(0, 240), regular_min=(0, 1440), courier_slots=(0, 1000),
                  seed=(1, 2**32-1))
    check(type(cfg) is dict and set(cfg) == set(fixed) | set(limits) | {'rates', 'synthetic'},
          'config.json', 'missing or unsupported fields; use exact template')
    for k, v in fixed.items():
        check(cfg[k] == v, f'config.json:{k}', f'expected {v}')
    check(type(cfg['synthetic']) is bool, 'config.json:synthetic', 'expected boolean')
    for k, (low, high) in limits.items():
        check(type(cfg[k]) is int and low <= cfg[k] <= high, f'config.json:{k}', 'invalid integer')
    check(cfg['start_utc_min'] + cfg['shift_min'] <= 1440 and cfg['regular_min'] <= cfg['shift_min'],
          'config.json:shift_min', 'shift crosses UTC midnight or regular allowance exceeds shift')
    rates = cfg['rates']
    check(type(rates) is dict and set(rates) == set(SCENARIOS), 'config.json:rates', 'expected low/base/high')
    for label, row in rates.items():
        check(type(row) is dict and set(row) == RATES, f'config.json:rates.{label}', 'wrong rate fields')
        for k, v in row.items():
            check(type(v) is int and 0 <= v <= 10**8, f'config.json:rates.{label}.{k}', 'invalid cents')
    return cfg


def load(folder, *, fleet=False):
    hashes = {}
    fields = FIELDS

    def text(name):
        path = folder / name
        if not path.exists() and name in ('assignments.csv', 'outcomes.csv', 'invoices.csv', 'activity.csv',
                                          'controls.csv', 'quotes.csv'):
            # Missing historical evidence is not permission to assume a zero.
            # Row-level reconciliation below the importer will gate the report.
            hashes[name] = None
            return fields[path.stem]+'\n'
        check(path.is_file() and not path.is_symlink() and path.stat().st_size <= 16_000_000,
              name, 'missing, linked or larger than 16 MB')
        raw = path.read_bytes()
        hashes[name] = hashlib.sha256(raw).hexdigest()
        try:
            return raw.decode('utf-8')
        except UnicodeError:
            raise Invalid(f'{name}: expected UTF-8') from None

    def rows(name):
        reader = csv.reader(io.StringIO(text(name+'.csv'), newline=''), strict=True)
        keys = fields[name].split(',')
        try:
            check(next(reader, None) == keys, f'{name}.csv:1', 'wrong header or unsupported fields')
            for row in reader:
                pos = f'{name}.csv:{reader.line_num}'
                check(len(row) == len(keys), pos, 'wrong column count')
                r = dict(zip(keys, row))
                try:
                    check(date.fromisoformat(r['day']).isoformat() == r['day'], pos+':day', 'use YYYY-MM-DD')
                except ValueError:
                    raise Invalid(pos+':day: expected UTC date YYYY-MM-DD') from None
                yield pos, r
        except csv.Error:
            raise Invalid(f'{name}.csv:{reader.line_num}: malformed CSV') from None

    c = parse_config(text('config.json'), fleet=fleet)
    if fleet:
        import terms
        fields = terms.fields(c)
        check(c['book'] == 'optional' or not (folder/'offers.csv').exists(), 'offers.csv',
              'unsupported: optional offer file in committed book')
    horizon = c['shift_min']
    days = {}
    for pos, r in rows('orders'):
        day = r['day']
        d = days.setdefault(day, SimpleNamespace(day=day, cfg=c, jobs={}, fleet={}, events={}, arcs={},
                            assignments={}, quotes={}, outcomes={}, invoices={}, activity={}, controls={}, sources={}))
        i = token(r['id'], pos+':id')
        check(i not in d.jobs, pos+':id', 'duplicate order')
        check(len(days) <= 31 and len(d.jobs) < 64, pos, 'pilot limit: 31 days, 64 orders per day')
        j = {k: uint(r[k+'_min'], pos+':'+k+'_min', horizon)*MIN
             for k in ('known', 'release', 'open', 'due', 'service')}
        j['qty'] = uint(r['qty'], pos+':qty', c['capacity'], 1)
        check(j['known'] <= j['release'], pos+':known_min', 'later than release')
        check(max(j['release'], j['open']) <= j['due'], pos+':due_min', 'reversed window or before release')
        check(j['service'] > 0, pos+':service_min', 'must be positive')
        d.jobs[i] = j
        d.sources[i] = pos
    check(days, 'orders.csv', 'no orders')
    previous = ('', -1, -1, '')
    for name in list(fields)[1:]:
        for pos, r in rows(name):
            check(r['day'] in days, pos+':day', 'unknown operating day')
            d = days[r['day']]
            target = getattr(d, name, None)
            if target is None:
                target = {}
                setattr(d, name, target)
            key = r.get('id', r.get('van', 'day'))
            if 'id' in r:
                check(key in d.jobs, pos+':id', 'unknown order')
                j = d.jobs[key]
            if name == 'arcs':
                key = (r['origin'], r['dest'])
            if name != 'events':
                check(key not in target, pos+':'+list(r)[1], 'duplicate record')
            if fleet and name in ('quotes', 'offers', 'activity', 'controls'):
                terms.read_row(d, name, key, pos, r)
            elif name == 'fleet':
                token(key, pos+':van')
                check(len(target) < 12, pos+':van', 'at most 12 vans')
                ids = r['initial_manifest'].split('|') if r['initial_manifest'] else []
                existing = {i for trip in target.values() for i in trip}
                check(len(set(ids)) == len(ids) and all(i in d.jobs and not d.jobs[i]['release']
                      and i not in existing for i in ids), pos+':initial_manifest', 'unknown, duplicate or unreleased cargo')
                check(sum(d.jobs[i]['qty'] for i in ids) <= c['capacity'], pos+':initial_manifest', 'overload')
                target[key] = ids
                d.sources['fleet', key] = pos
            elif name == 'events':
                t = uint(r['at_min'], pos+':at_min', horizon, 1)*MIN
                kind = r['event']
                check(kind in ('cancel', 'release'), pos+':event', 'unknown event')
                order = (d.day, t, int(kind == 'release'), key)
                check(order > previous, pos+':at_min', 'duplicate or unsorted event (cancel before release, then ID)')
                previous = order
                check((t == j['release'] if kind == 'release' else t > j['release']), pos+':at_min', 'event conflicts with release')
                check((kind, key) not in d.sources, pos+':id', 'duplicate event')
                d.sources[kind, key] = pos
                target.setdefault(t, {'release': [], 'cancel': []})[kind].append(key)
            elif name == 'arcs':
                for k in ('origin', 'dest'):
                    check(r[k] == DEPOT or r[k] in d.jobs, pos+':'+k, 'unknown endpoint')
                check(key[0] != key[1], pos+':dest', 'diagonal is implicit')
                target[key] = tuple(uint(r[k], pos+':'+k, 2**32-2, 1) for k in ('time_ms', 'distance_mm'))
                d.sources['arc', key] = pos
            elif name == 'assignments':
                check(uint(r['at_min'], pos+':at_min', horizon)*MIN == j['release'] > 0,
                      pos+':at_min', 'decide at release only; use fleet for initial work')
                action = r['action']
                check(action in ('internal', 'external', 'unserved') or (fleet and action == 'declined'),
                      pos+':action', 'unknown action')
                if action == 'internal':
                    check(r['van'] in d.fleet, pos+':van', 'unknown van')
                    seq = uint(r['sequence'], pos+':sequence', 64, 1)
                else:
                    check(not r['van'] and not r['sequence'], pos+':van', 'unexpected driver commitment')
                    seq = 0
                target[key] = (action, r['van'], seq)
                d.sources['assignment', key] = pos
            elif name == 'quotes':
                q = {k: uint(r[k], pos+':'+k, horizon if k.endswith('_min') else 10**9)
                     for k in ('known_min', 'expires_min', 'eta_min', 'fee', 'cancel_fee')}
                check(j['known'] <= q['known_min']*MIN <= q['expires_min']*MIN, pos+':known_min', 'invalid quote interval')
                check(q['eta_min'] > 0, pos+':eta_min', 'positive ETA required')
                q['eligible'] = uint(r['eligible'], pos+':eligible', 1)
                target[key] = q
            elif name == 'outcomes':
                check(r['status'] in ('completed', 'canceled', 'unserved') or (fleet and r['status'] == 'declined'),
                      pos+':status', 'unknown outcome')
                start = None
                if r['status'] == 'completed':
                    start = uint(r['service_start_ms'], pos+':service_start_ms', horizon*MIN)
                    check(start >= max(j['release'], j['open']), pos+':service_start_ms', 'service before release/open')
                else:
                    check(not r['service_start_ms'], pos+':service_start_ms', 'unexpected service')
                check(not r['van'] or r['van'] in d.fleet, pos+':van', 'unknown van')
                target[key] = dict(status=r['status'], start=start, van=r['van'])
                d.sources['outcome', key] = pos
            elif name == 'invoices':
                target[key] = {k: uint(r[k], pos+':'+k) for k in ('fee', 'cancel_fee')}
                d.sources['invoice', key] = pos
            elif name == 'activity':
                check(key in d.fleet, pos+':van', 'unknown van')
                target[key] = dict(mm=uint(r['distance_mm'], pos+':distance_mm'),
                                   ms=uint(r['duty_ms'], pos+':duty_ms', horizon*MIN))
                check(bool(target[key]['mm']) == bool(target[key]['ms']), pos+':duty_ms',
                      'distance and duty must both be positive or both zero')
                d.sources['activity', key] = pos
            elif name == 'controls':
                target[key] = {k: uint(r[k], pos+':'+k) for k in list(r)[1:]}
                d.sources['controls'] = pos
    for d in days.values():
        finish(d)
        if fleet:
            terms.finish(d)
    if fleet and c['book'] == 'optional':
        check(any(j['tier'] == 'optional' for d in days.values() for j in d.jobs.values()),
              'offers.csv:tier', 'unsupported: no identified optional offers')
    return c, [days[k] for k in sorted(days)], hashes


def finish(d):
    check(d.fleet, 'fleet.csv:day', 'missing operating day for '+next(iter(d.sources.values())))
    initial = {i for trip in d.fleet.values() for i in trip}
    for i, j in d.jobs.items():
        if j['release']:
            check(('release', i) in d.sources, d.sources[i]+':release_min', 'missing release event')
        else:
            check(i in initial, d.sources[i]+':id', 'missing initial manifest')
    nodes = [DEPOT, *d.jobs]
    for a in nodes:
        for b in nodes:
            if a != b:
                check((a, b) in d.arcs, 'arcs.csv:origin,dest', 'missing directed pair for '+
                      d.sources.get(a, 'depot')+' to '+d.sources.get(b, 'depot'))
    # Removing a stop must not make the remaining promises later. The native
    # policy assumes a shortest-time closure when testing partial manifests.
    for (a, b), (duration, _) in d.arcs.items():
        for k in nodes:
            if k not in (a, b):
                check(duration <= d.arcs[a, k][0] + d.arcs[k, b][0],
                      d.sources['arc', (a, b)]+':time_ms', 'not shortest-time closed')
    for event in d.events.values():
        for van in d.fleet:
            batch = [i for i in event['release'] if d.assignments.get(i, ('', '', 0))[1] == van]
            if not batch:
                continue
            pos = d.sources['assignment', batch[0]]
            check(sorted(d.assignments[i][2] for i in batch) == list(range(1, len(batch)+1)),
                  pos+':sequence', 'duplicate or non-contiguous manifest positions')
            check(sum(d.jobs[i]['qty'] for i in batch) <= d.cfg['capacity'], pos+':van', 'batch overload')
