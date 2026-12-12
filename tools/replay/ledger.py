"""Back-office evidence is joined here, not passed to the road policy."""
from inputs import MIN, KM, SCENARIOS, check, Invalid
from simulation import State, simulate, visible

MODES = ('observed', 'incumbent', 'insertion', 'policy')
COSTS = ('courier', 'cancellation', 'distance', 'labor', 'overtime', 'penalties', 'disruption')


def observed(d, *, invoice_rule=None):
    issues, jobs = [], {}
    cancels = {i: at for at, e in d.events.items() for i in e['cancel']}
    initial = {i: v for v, trip in d.fleet.items() for i in trip}
    for i, j in d.jobs.items():
        row = d.sources[i]
        assignment = ('internal', initial[i], 0) if i in initial else d.assignments.get(i)
        if not assignment:
            issues.append(row+':id — missing release assignment')
        action, driver, _ = assignment or ('unknown', '', None)
        out = d.outcomes.get(i)
        if not out:
            issues.append(row+':id — missing outcome')
        r = dict(out or dict(status='unknown', start=None, van=''), action=action)
        jobs[i] = r
        if out:
            source = d.sources['outcome', i]
            if (r['status'] == 'unserved') != (action == 'unserved'):
                issues.append(source+':status — assignment and outcome disagree')
            if r['van'] != driver:
                issues.append(source+':van — driver commitment mismatch')
            if r['status'] == 'canceled' and i not in cancels:
                issues.append(source+':status — no cancellation event')
            if r['start'] is not None and i in cancels and cancels[i] < r['start']:
                issues.append(source+':service_start_ms — service after cancellation')
        invoice = d.invoices.get(i)
        if action != 'external':
            if invoice is not None:
                issues.append(d.sources['invoice', i]+':id — unexpected invoice')
            continue
        q = visible(d, i)
        if not q or not q['eligible']:
            issues.append(row+':id — no eligible contemporaneous quote')
        if invoice is None:
            issues.append(row+':id — missing courier invoice')
            r.update(fee=None, cancel_fee=None)
        else:
            r.update(invoice)
            if q and out:
                if invoice_rule:
                    expected = invoice_rule(q, cancels.get(i), out['status'])
                else:
                    expected = (0, q['cancel_fee']) if out['status'] == 'canceled' else (q['fee'], 0)
                if (r['fee'], r['cancel_fee']) != expected:
                    issues.append(d.sources['invoice', i]+':fee,cancel_fee — quote/invoice mismatch')
    for van in d.fleet:
        starts = sorted((r['start'], i) for i, r in jobs.items() if r['van'] == van and r['start'] is not None)
        if starts and starts[0][0] == 0:
            issues.append(d.sources['outcome', starts[0][1]]+':service_start_ms — no time for depot departure')
        for (prev, _), (start, i) in zip(starts, starts[1:]):
            if prev == start:
                issues.append(d.sources['outcome', i]+':service_start_ms — simultaneous driver commitments')
    if set(d.activity) != set(d.fleet):
        issues.extend(d.sources['fleet', v]+':van — missing recorded activity' for v in sorted(d.fleet.keys()-d.activity.keys()))
    totals = d.controls.get('day')
    if not totals:
        issues.append('controls.csv:day — missing independent totals')
    else:
        for status in ('completed', 'canceled', 'unserved'):
            if sum(r['status'] == status for r in jobs.values()) != totals[status]:
                issues.append(d.sources['controls']+f':{status} — outcome count mismatch')
        if sum(sum(v.values()) for v in d.invoices.values()) != totals['external_spend']:
            issues.append(d.sources['controls']+':external_spend — invoice total mismatch')
    coverage = dict(orders=len(jobs), outcomes=len(d.outcomes), assignments=len(initial)+len(d.assignments),
                    invoices=sum(i in d.invoices for i, r in jobs.items() if r['action'] == 'external'),
                    expected_invoices=sum(r['action'] == 'external' for r in jobs.values()),
                    vans=len(d.fleet), activity=len(d.activity))
    return dict(jobs=jobs, activity=d.activity, changes=totals['changes'] if totals else None), issues, coverage


def charge(amount, rate, unit):
    return (amount*rate + unit//2)//unit


def price(d, run, observed_ok=True):
    rows = run['jobs']
    check(set(rows) == set(d.jobs), 'ledger', 'missing orders')
    totals = {s: sum(r['status'] == s for r in rows.values()) for s in ('completed', 'canceled', 'unserved', 'unknown')}
    check(sum(totals.values()) == len(rows), 'ledger', 'unknown disposition')
    late = {i for i, r in rows.items() if r['start'] is not None and r['start'] > d.jobs[i]['due']}
    totals.update(late=len(late), outsourced=sum(r['action'] == 'external' for r in rows.values()),
                  changes=run['changes'])
    complete = len(run['activity']) == len(d.fleet)
    mm = sum(v['mm'] for v in run['activity'].values())
    duty = sum(v['ms'] for v in run['activity'].values())
    overtime = sum(max(0, v['ms']-d.cfg['regular_min']*MIN) for v in run['activity'].values())
    totals.update(mm=mm if complete else None, duty_ms=duty if complete else None,
                  overtime_ms=overtime if complete else None)
    fees = [r for r in rows.values() if r['action'] == 'external']
    known = all(r['action'] != 'unknown' for r in rows.values()) and all(r['fee'] is not None for r in fees)
    totals['external_spend'] = sum(r['fee']+r['cancel_fee'] for r in fees) if known else None
    run.update(metrics=totals, costs={})
    for i, r in rows.items():
        r['late'] = i in late
        r['penalty'] = None if r['status'] == 'unknown' else (
            d.cfg['rates']['base']['unserved'] if r['status'] == 'unserved' else
            d.cfg['rates']['base']['late'] if i in late else 0)
    if not observed_ok:
        return
    for label, rates in d.cfg['rates'].items():
        costs = dict(courier=sum(r['fee'] for r in fees), cancellation=sum(r['cancel_fee'] for r in fees),
                     distance=charge(mm, rates['per_km'], KM), labor=charge(duty-overtime, rates['per_hour'], 60*MIN),
                     overtime=charge(overtime, rates['overtime_hour'], 60*MIN),
                     penalties=totals['unserved']*rates['unserved']+len(late)*rates['late'],
                     disruption=run['changes']*rates['change'])
        costs['total'] = sum(costs.values())
        check(costs['total'] == sum(costs[k] for k in COSTS) and costs['courier']+costs['cancellation'] == totals['external_spend'],
              'ledger', 'cost imbalance')
        run['costs'][label] = costs


def difference(a, b):
    return {k: a[k]-b[k] if a[k] is not None and b[k] is not None else None for k in a}


def comparison(runs):
    old, new = runs['incumbent'], runs['policy']
    losses, recovered = [], []
    for i, baseline in old['jobs'].items():
        r = new['jobs'][i]
        if (r['status'] == 'unserved' and baseline['status'] != 'unserved') or (
                baseline['status'] == 'completed' and (r['status'] != 'completed' or r['late'])):
            losses.append(i)
        if baseline['action'] == 'external' and baseline['status'] == 'completed' and r['action'] == 'internal' and r['status'] == 'completed':
            recovered.append(i)
    return dict(recovered=sorted(recovered), service_losses=sorted(losses),
                delta=difference(new['metrics'], old['metrics']),
                waterfall=difference(old['costs']['base'], new['costs']['base']),
                net={k: old['costs'][k]['total']-new['costs'][k]['total'] for k in SCENARIOS})


def reconcile(d, facts, incumbent):
    """Conservative pilot gates, not calibrated statistical tolerances."""
    issues = []
    for van, actual in d.activity.items():
        model = incumbent['activity'][van]
        for unit, name in [('mm', 'distance_mm'), ('ms', 'duty_ms')]:
            if abs(model[unit]-actual[unit])*10 > actual[unit]:
                issues.append(d.sources['activity', van]+':'+name+' — van residual exceeds 10% of observed')
    for i, actual in facts['jobs'].items():
        sim = incumbent['jobs'][i]
        def disposition(r):
            return r['status'], r['action'], r['start'] is not None and r['start'] > d.jobs[i]['due']
        if disposition(actual) != disposition(sim):
            issues.append(d.sources[i]+':id — incumbent outcome or appointment not reproduced')
    return issues


def evaluate(d, exe, saved=None):
    State(d)  # reject impossible starting custody/returns even if history is missing
    facts, issues, coverage = observed(d)
    runs = {'observed': facts}
    if coverage['assignments'] == len(d.jobs):
        try:
            runs['incumbent'] = simulate(d, 'incumbent')
        except Invalid as exc:
            if not str(exc).startswith('assignments.csv:'):
                raise
            issues.append(str(exc)+' — recorded assignment not reproducible')
    if 'incumbent' in runs:
        issues.extend(reconcile(d, facts, runs['incumbent']))
    for mode in ('insertion', 'policy'):
        runs[mode] = simulate(d, mode, exe, saved[mode] if saved is not None else None)
    for mode, run in runs.items():
        price(d, run, mode != 'observed' or not issues)
    item = dict(day=d.day, issues=issues, coverage=coverage, runs=runs,
                known={i: dict(j, quote=visible(d, i), cancel_ms=next((t for t, e in d.events.items()
                         if i in e['cancel']), None)) for i, j in d.jobs.items()},
                controls=d.controls.get('day'), initial=d.fleet, assignments=d.assignments, invoices=d.invoices)
    if 'incumbent' in runs:
        incumbent = runs['incumbent']
        item['residual'] = difference(incumbent['metrics'], facts['metrics'])
        item['comparison'] = comparison(runs)
    return item


def aggregate(days):
    issues = sum(len(d['issues']) for d in days)
    totals = {}
    for mode in MODES:
        if not all(mode in day['runs'] for day in days):
            continue
        runs = [day['runs'][mode] for day in days]
        metrics = {k: None if any(r['metrics'][k] is None for r in runs) else sum(r['metrics'][k] for r in runs)
                   for k in runs[0]['metrics']}
        totals[mode] = dict(metrics=metrics, total=sum(r['costs']['base']['total'] for r in runs)
                            if all(r['costs'] for r in runs) else None)
    summary = dict(issues=issues, totals=totals, headline=None, reason='Incomplete or inconsistent historical evidence')
    if 'incumbent' not in totals:
        return summary
    comps = [day['comparison'] for day in days]
    losses = sum(len(c['service_losses']) for c in comps)
    net = {label: sum(c['net'][label] for c in comps) for label in SCENARIOS}
    waterfall = {k: sum(c['waterfall'][k] for c in comps) for k in (*COSTS, 'total')}
    recovered = sum(len(c['recovered']) for c in comps)
    extra = -sum(waterfall[k] for k in ('distance', 'labor', 'overtime', 'disruption'))
    check(net['base'] == waterfall['total'] == sum(waterfall[k] for k in COSTS), 'ledger', 'week imbalance')
    summary.update(losses=losses, recovered=recovered, waterfall=waterfall, net=net,
                   delta=difference(totals['policy']['metrics'], totals['incumbent']['metrics']),
                   extra_internal=extra, break_even_external=extra-waterfall['penalties'])
    if not issues and not losses:
        summary.update(headline=net, reason=None)
    elif losses and not issues:
        summary['reason'] = 'Service deteriorated on at least one commitment'
    return summary
