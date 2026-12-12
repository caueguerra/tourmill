"""Explicit v2 market terms. Never infer binding offers from the v1 ETA or invoices."""
from inputs import DEPOT, FIELDS, MIN, check, uint
from simulation import visible

RESERVE = 'zz_RESERVE'
GRID = (80, 90, 100, 110, 120)


def validate_config(c):
    check(type(c) is dict and c.get('version') == 'replay-v2', 'config.json:version',
          'unsupported: fleet requires replay-v2, not v1 ETA, cancellation or duty terms')
    c.setdefault('book', 'committed')
    fixed = dict(timezone='UTC', currency='USD', time_unit='ms', distance_unit='mm',
                 slots_rule='daily', invoice_rule='pickup', wage_rule='sunk_until')
    limits = dict(start_utc_min=(0, 1439), shift_min=(1, 1440), capacity=(1, 10000),
                  reload_min=(0, 240), courier_slots=(0, 1000), seed=(1, 2**32-1),
                  sunk_until_min=(0, 1440), cutoff_min=(0, 1440))
    check(set(c) == set(fixed) | set(limits) | {'version','book','synthetic','rates','reserve'},
          'config.json', 'unsupported or missing v2 fields')
    for k, v in fixed.items():
        check(c[k] == v, 'config.json:'+k, 'unsupported term; expected '+v)
    for k, (lo, hi) in limits.items():
        check(type(c[k]) is int and lo <= c[k] <= hi, 'config.json:'+k, 'invalid integer')
    check(type(c['synthetic']) is bool, 'config.json:synthetic', 'boolean required')
    check(c['book'] in ('committed','optional'), 'config.json:book', 'unknown demand scope')
    check(max(c['sunk_until_min'], c['cutoff_min']) <= c['shift_min'] <= 1440-c['start_utc_min'],
          'config.json:shift_min', 'invalid cutoff, sunk boundary or overnight shift')
    for k, keys in [('rates', {'per_km','overtime_hour','change','unserved','late'}),
                    ('reserve', {'vehicle','driver','overhead'})]:
        check(type(c[k]) is dict and set(c[k]) == keys and all(type(v) is int and 0 <= v <= 10**8
              for v in c[k].values()), 'config.json:'+k, 'expected bounded cents and exact fields')
    check(c['reserve']['vehicle'] and c['reserve']['driver'], 'config.json:reserve', 'van and driver must be priced')


def fields(c):
    headers = dict(FIELDS, quotes='day,id,known_min,expires_min,eligible,pickup_min,start_min,capacity,fee',
                   activity=FIELDS['activity']+',last_return_ms')
    if c['book'] == 'optional':
        headers['offers'] = 'day,id,tier,known_min,margin,decline_penalty'
        headers['controls'] += ',optional_offered,declined'
    return headers


def read_row(d, name, key, pos, r):
    end = d.cfg['shift_min']
    if name == 'activity':
        check(key in d.fleet, pos+':van', 'unknown van')
        mm = uint(r['distance_mm'], pos+':distance_mm')
        ms = uint(r['duty_ms'], pos+':duty_ms', end*MIN)
        last = uint(r['last_return_ms'], pos+':last_return_ms', end*MIN, ms)
        check(bool(mm) == bool(ms) == bool(last), pos+':last_return_ms', 'inconsistent idle activity')
        d.activity[key] = dict(mm=mm, ms=ms, last=last)
        d.sources['activity', key] = pos
    elif name == 'controls':
        d.controls[key] = {k: uint(v, pos+':'+k) for k, v in r.items() if k != 'day'}
        d.sources['controls'] = pos
    elif name == 'quotes':
        j = d.jobs[key]
        q = {k: uint(r[k], pos+':'+k, end) for k in ('known_min','expires_min')}
        check(j['release'] and j['known'] <= q['known_min']*MIN <= q['expires_min']*MIN,
              pos+':known_min', 'invalid quote chronology')
        q['eligible'] = uint(r['eligible'], pos+':eligible', 1)
        if q['eligible']:
            q['fee'] = uint(r['fee'], pos+':fee', 10**9, 1)
            q['capacity'] = uint(r['capacity'], pos+':capacity', 10000, 1)
            q['pickup_min'] = uint(r['pickup_min'], pos+':pickup_min', end, max(j['release']//MIN, q['known_min']))
            q['start_min'] = uint(r['start_min'], pos+':start_min', end, q['pickup_min'])
        else:
            check(not any(r[k] for k in ('pickup_min','start_min','capacity','fee')), pos+':eligible',
                  'unavailable quotes require blank terms')
        d.quotes[key] = q
        d.sources['quote', key] = pos
    else:
        j = d.jobs[key]
        check(j['release'] and r['tier'] in ('committed','optional'), pos+':tier', 'expected explicit release tier')
        known = uint(r['known_min'], pos+':known_min', j['release']//MIN, j['known']//MIN)
        if r['tier'] == 'optional':
            margin = uint(r['margin'], pos+':margin', 10**9)
            penalty = uint(r['decline_penalty'], pos+':decline_penalty', 10**9)
        else:
            check(not r['margin'] and not r['decline_penalty'], pos+':margin', 'committed work is cost-only')
            margin = penalty = None
        d.offers[key] = dict(tier=r['tier'], known_min=known, margin=margin, decline_penalty=penalty)


def finish(d):
    check(RESERVE not in d.fleet and len(d.fleet) < 12, 'fleet.csv:van', 'reserve ID collision or no room for reserve')
    d.gaps = []
    optional = d.cfg['book'] == 'optional'
    totals = d.controls.get('day', {})
    for i, j in d.jobs.items():
        j['tier'] = 'committed'
        if j['release'] and optional:
            check(i in getattr(d, 'offers', {}), d.sources[i]+':id', 'unsupported: missing tier or margin history')
            j.update(d.offers[i])
        if j['release'] and not visible(d, i):
            d.gaps.append(d.sources[i]+':id — missing contemporaneous quote or explicit unavailability')
        action = d.assignments.get(i, (None,))[0]
        status = d.outcomes.get(i, {}).get('status')
        check(j['tier'] == 'optional' or 'declined' not in (action, status), d.sources[i]+':id',
              'a committed delivery cannot be declined; record failures as unserved')
        if (action == 'declined') != (status == 'declined'):
            d.gaps.append(d.sources[i]+':id — declined offer outcome mismatch')
    if optional:
        count = sum(j['tier'] == 'optional' for j in d.jobs.values())
        declined = sum(r['status'] == 'declined' for r in d.outcomes.values())
        if totals.get('optional_offered') != count or totals.get('declined') != declined:
            d.gaps.append('controls.csv:optional_offered,declined — incomplete offer history')


def feasible(d, i):
    j, q = d.jobs[i], visible(d, i)
    if not q or not q['eligible']:
        return False
    pickup, start = q['pickup_min']*MIN, q['start_min']*MIN
    return (0 < j['qty'] <= q['capacity'] and j['release'] <= pickup <= d.cfg['cutoff_min']*MIN
            and max(j['open'], pickup+d.arcs[DEPOT, i][0]) <= start <= j['due']
            and start+j['service'] <= d.cfg['shift_min']*MIN)


def invoice(q, cancel, status):
    """Canceled after depot handoff: full price as cancellation, not two charges."""
    if status != 'canceled':
        return q['fee'], 0
    return 0, q['fee'] if cancel is not None and cancel >= q['pickup_min']*MIN else 0
