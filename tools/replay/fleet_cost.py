"""Independent executed-cost ledger and paired comparisons; all prices are USD cents."""
import economic
import ledger
from inputs import KM, MIN, Invalid, check
from simulation import State, visible
from terms import RESERVE, GRID, invoice

LINES = ('committed_fees','optional_fees','vehicle','labor','disruption','service_penalty','decline_penalty')
MODES = economic.POLICIES
NOMINAL = ('road','road_plus','myopic','myopic_plus','candidate','candidate_plus','candidate_minus')


def baseline(d):
    State(d)
    facts, issues, coverage = ledger.observed(d, invoice_rule=invoice)
    issues.extend(d.gaps)
    releases = [i for i, j in d.jobs.items() if j['release']]
    coverage.update(releases=len(releases), quote_records=sum(visible(d, i) is not None for i in releases))
    for i, row in facts['jobs'].items():
        q = visible(d, i)
        if row['action'] == 'external' and row['start'] is not None and q and q['eligible']:
            if row['start'] < q['pickup_min']*MIN:
                issues.append(d.sources['outcome', i]+':service_start_ms — before carrier pickup')
    incumbent = None
    if coverage['assignments'] == len(d.jobs):
        try:
            incumbent, _ = economic.simulate(d, 'incumbent')
        except Invalid as error:
            if not str(error).startswith(('assignments.csv:', 'decision:external')):
                raise
            issues.append(str(error)+' — historical assignment not reproducible')
    if incumbent:
        issues.extend(ledger.reconcile(d, facts, incumbent))
        for v, a in d.activity.items():
            if abs(incumbent['activity'][v]['last']-a['last'])*10 > a['last']:
                issues.append(d.sources['activity', v]+':last_return_ms — return residual exceeds 10%')
    return facts, incumbent, issues, coverage


def price(d, run, *, complete=True):
    jobs, rates = run['jobs'], d.cfg['rates']
    check(jobs.keys() == d.jobs.keys(), 'ledger', 'missing jobs')
    totals = {k: 0 for k in LINES}
    metrics = {k: 0 for k in ('completed','canceled','declined','unserved','unknown','late','external',
                              'committed','committed_done','optional','optional_done','low','low_done')}
    metrics.update(changes=run['changes'], mm=0, paid_ms=0)
    earned = 0
    for i, r in jobs.items():
        j, status = d.jobs[i], r['status']
        done = status == 'completed'
        tier = j['tier']
        metrics[status] += 1
        metrics[tier] += 1
        metrics[tier+'_done'] += int(done)
        metrics['external'] += int(r['action'] == 'external')
        if tier == 'optional' and j['margin'] <= 1250:
            metrics['low'] += 1
            metrics['low_done'] += int(done)
        late = done and r['start'] > j['due']
        metrics['late'] += int(late)
        r['late'] = late
        r['earned'] = j['margin'] if tier == 'optional' and done else 0
        earned += r['earned']
        r['penalty'] = (j['decline_penalty'] if status == 'declined' else
                        rates['unserved'] if status == 'unserved' else rates['late'] if late else 0)
        totals['decline_penalty' if status == 'declined' else 'service_penalty'] += r['penalty']
        if r['action'] == 'external' and complete:
            totals[tier+'_fees'] += r['fee']+r['cancel_fee']
    for v in run['activity'].values():
        v['paid_ms'] = max(0, v['last']-d.cfg['sunk_until_min']*MIN)
        v['vehicle'] = ledger.charge(v['mm'], rates['per_km'], KM)
        v['labor'] = ledger.charge(v['paid_ms'], rates['overtime_hour'], 60*MIN)
        for k in ('mm','paid_ms'):
            metrics[k] += v[k]
        for k in ('vehicle','labor'):
            totals[k] += v[k]
    if len(run['activity']) != len(d.fleet):
        metrics['mm'] = metrics['paid_ms'] = None
    check(sum(metrics[k] for k in ('completed','canceled','declined','unserved','unknown')) == len(jobs),
          'ledger', 'disposition mismatch')
    run['metrics'] = metrics
    run['active'] = bool(run['activity'].get(RESERVE, {}).get('mm'))
    run['money'] = None
    if not complete:
        return run
    totals['disruption'] = run['changes']*rates['change']
    variable = sum(totals.values())
    check(variable == sum(v['vehicle']+v['labor'] for v in run['activity'].values()) +
          sum(r['penalty']+r.get('fee',0)+r.get('cancel_fee',0) for r in jobs.values())+totals['disruption'],
          'ledger', 'cash conservation failed')
    fixed = sum(d.cfg['reserve'].values()) if RESERVE in d.fleet else 0
    run['money'] = dict(**totals, optional_earned=earned, variable=variable, fixed=fixed,
                        scheduled=variable+fixed, on_use=variable+fixed*run['active'],
                        contribution=earned-variable-fixed)
    return run


def service_ok(old, new):
    if not old or not new or old.get('diagnostics') or new.get('diagnostics'):
        return False
    a, b = old['metrics'], new['metrics']
    if b['unserved'] or b['late'] or b['unknown']:
        return False
    # Do not trade an incumbent completion for a higher-margin order.
    return (all(b[k] >= a[k] for k in ('completed','committed_done','optional_done','low_done'))
            and all(new['jobs'][i]['status'] == 'completed' for i, r in old['jobs'].items()
                    if r['status'] == 'completed'))


def pair(old, new):
    a, b = old['money'], new['money']
    bridge = {k: a[k]-b[k] for k in LINES}
    bridge['optional_earned'] = b['optional_earned']-a['optional_earned']
    before = sum(bridge.values())
    check(before == a['variable']-b['variable']+bridge['optional_earned'], 'ledger', 'waterfall imbalance')
    return dict(before=before, active=int(new['active']), scheduled=before-b['fixed'],
                on_use=before-(b['on_use']-b['variable']), waterfall=bridge, ok=service_ok(old, new),
                changes=sum(old['jobs'][i]['action'] != r['action'] for i,r in new['jobs'].items()))


def combine(rows):
    sums = {k: sum(row[k] for row in rows) for k in ('before','scheduled','on_use','active','changes')}
    sums['actions_changed'] = sum(row.get('actions_changed', 0) for row in rows)
    sums['blocked_days'] = sum(not row['ok'] for row in rows)
    sums['waterfall'] = {k: sum(row['waterfall'][k] for row in rows) for k in rows[0]['waterfall']}
    # Floor to the highest whole cent not exceeding the break-even threshold.
    sums['daily'] = sums['before']//len(rows)
    sums['active_daily'] = sums['before']//sums['active'] if sums['active'] else None
    return sums


def evaluate(d, evidence, binaries, saved=None):
    facts, incumbent, issues, coverage = evidence
    runs = {'observed': price(d, facts, complete=not issues)}
    if incumbent:
        runs['incumbent'] = price(d, incumbent)
    records, sweeps = {}, {}

    def replay(key, mode, size, percent=100, zero=False, fixed=None):
        arm = economic.scenario(d, size, percent, zero)
        if arm is None:
            return None
        prior = records[fixed] if fixed else saved[key] if saved is not None else None
        if fixed or saved is not None:
            check(type(prior) is list, 'decisions', 'missing saved decisions')
        run, steps = economic.simulate(arm, mode, binaries, prior)
        if not fixed:
            records[key] = steps
        run['fleet'] = sorted(arm.fleet)
        return price(arm, run)

    for mode in MODES:
        for size, suffix in [('current',''), ('plus','_plus')]:
            runs[mode+suffix] = replay(mode+suffix, mode, size)
    minus = replay('candidate_minus', 'candidate', 'minus')
    if minus:
        runs['candidate_minus'] = minus
    for pct in (*GRID, 'zero'):
        for style in ('fixed','redispatch'):
            key = f'{style}_{pct}'
            pair_runs = []
            for size, suffix in [('current',''), ('plus','_plus')]:
                nominal = 'candidate'+suffix
                if pct == 100:
                    run = runs[nominal]
                else:
                    run = replay(key+suffix, 'candidate', size, 100 if pct == 'zero' else pct,
                                 zero=pct == 'zero', fixed=nominal if style == 'fixed' else None)
                pair_runs.append(run)
            sweep = pair(*pair_runs)
            switches = []
            for base, run in zip(('candidate','candidate_plus'), pair_runs):
                for i, r in sorted(run['jobs'].items()):
                    nominal_action = runs[base]['jobs'][i]['action']
                    if r['action'] != nominal_action:
                        q = visible(d, i) or {}
                        switches.append(dict(fleet=base, order=i, nominal=nominal_action,
                                             action=r['action'], quote_fee=q.get('fee')))
            sweep['switches'] = switches
            sweep['actions_changed'] = len(switches)
            sweep['ok'] &= all(service_ok(incumbent, run) for run in pair_runs)
            sweep['service'] = [r['metrics'] for r in pair_runs]
            sweeps[key] = sweep
    if saved is not None:
        check(records == saved, 'decisions', 'unexpected scenario or decision drift')
    for name, run in runs.items():
        if name not in ('observed','incumbent'):
            run['ok'] = service_ok(incumbent, run)
    cancellations = {i:t for t,e in d.events.items() for i in e['cancel']}
    item = dict(day=d.day, issues=issues, coverage=coverage, runs=runs, sweeps=sweeps,
                jobs={i: dict(j, quote=visible(d,i), invoice=d.invoices.get(i), cancel_ms=cancellations.get(i))
                      for i,j in d.jobs.items()}, initial=d.fleet, assignments=d.assignments, controls=d.controls.get('day'))
    return item, records


def summarize(days):
    sweeps = {k: combine([d['sweeps'][k] for d in days]) for k in days[0]['sweeps']}
    base = sweeps['redispatch_100']
    issues = sum(len(d['issues']) for d in days)
    totals = {}
    for key in ('observed','incumbent',*NOMINAL):
        if not all(key in d['runs'] for d in days):
            continue
        runs = [d['runs'][key] for d in days]
        def add(field):
            return {k: sum(r[field][k] for r in runs) if all(r[field][k] is not None for r in runs) else None
                    for k in runs[0][field]}
        totals[key] = dict(metrics=add('metrics'), money=add('money') if all(r['money'] for r in runs) else None,
                           blocked=sum(not r.get('ok', True) for r in runs),
                           unsupported=sum(bool(r.get('diagnostics')) for r in runs))
    reason = None
    if issues or 'incumbent' not in totals:
        reason = 'Historical evidence is incomplete or inconsistent.'
    elif any(totals[k]['unsupported'] for k in ('candidate', 'candidate_plus')):
        reason = 'Unsupported mandatory recourse. Diagnostic insertion is not Wave 6B.'
    elif base['blocked_days']:
        reason = 'Service gate failed. Lower spend is not equivalent service.'
    conditions = {}
    for basis in ('scheduled','on_use'):
        values = [x[basis] for x in sweeps.values() if not x['blocked_days']]
        conditions[basis] = ('withheld' if reason else 'sensitive' if len(values) != len(sweeps) or min(values) <= 0 < max(values)
                             else 'positive on tested grid' if min(values) > 0 else 'does not pay on tested grid')
    current = current_bridge = None
    if not issues and 'incumbent' in totals and not totals['candidate']['blocked']:
        current_bridge = combine([pair(d['runs']['incumbent'], d['runs']['candidate']) for d in days])['waterfall']
        current = sum(current_bridge.values())
    coverage = {k: sum(d['coverage'][k] for d in days) for k in days[0]['coverage']}
    return dict(headline=None if reason else base, reason=reason, issues=issues, coverage=coverage,
                current_gain=current, current_bridge=current_bridge, conditions=conditions, totals=totals, sweeps=sweeps)
