"""Self-contained v2 memo. Only escaped strings and integer-derived values enter HTML."""
import csv
from inputs import KM, MIN
from report import STYLE, esc, json_text, minute, money, safe, table, tiles, units
from terms import GRID

NAMES = {'observed':'Observed', 'incumbent':'Incumbent replay', 'road':'Road · N', 'road_plus':'Road · N+1',
         'myopic':'Myopic · N', 'myopic_plus':'Myopic · N+1', 'candidate':'6B · N',
         'candidate_plus':'6B · N+1', 'candidate_minus':'6B · N−1'}
LABELS = dict(committed_fees='Committed courier fees avoided', optional_fees='Optional courier fees avoided',
              vehicle='Variable van cost', labor='Incremental labor', disruption='Commitment changes',
              service_penalty='Service penalties', decline_penalty='Decline penalties', optional_earned='Optional margin change')


def waterfall(base):
    amounts = [(v,base['waterfall'][k]) for k,v in LABELS.items()]
    amounts += [('Staffed van · scheduled',base['scheduled']-base['before'])]
    marks = [0]
    for _, amount in amounts:
        marks.append(marks[-1]+amount)
    floor = min(marks)
    span = max(1, max(marks)-floor)
    bars = []
    for (label, amount), start in zip(amounts+[('Net after fixed charge',base['scheduled'])], marks[:-1]+[0], strict=True):
        offset = 100*(min(start, start+amount)-floor)/span
        color = 'down' if amount < 0 else 'up'
        bars.append(f'<div class="step"><span>{esc(label)}</span><div><i class="{color}" '
                    f'style="margin-left:{offset:.4f}%;width:{100*abs(amount)/span:.4f}%"></i></div>'
                    f'<b>{money(amount)}</b></div>')
    return ''.join(bars)


def ratio(m, k):
    return f"{m[k+'_done']} / {m[k]}" if m[k] else '—'


def gate(run):
    if run.get('unsupported') or run.get('diagnostics'):
        return 'Unsupported · diagnostic'
    if run.get('blocked') or not run.get('ok', True):
        return 'Withheld'
    return 'Check evidence' if not run['money'] else 'Reference / passes'


def totals_table(totals):
    rows = []
    for name, label in NAMES.items():
        if name not in totals:
            continue
        run = totals[name]
        m, cash = run['metrics'], run['money']
        rows.append([label, gate(run), m['completed'], m['late'], m['unserved'], m['canceled'],
                     ratio(m,'committed'), ratio(m,'optional'), ratio(m,'low'), m['declined'], m['external'],
                     money(cash['scheduled'] if cash else None), money(cash['on_use'] if cash else None)])
    return table(['Run','Service / scope','Done','Missed SLA','Unserved','Canceled','Committed','Optional',
                  'Low margin','Declined','Bookings','Cost scheduled','Cost on use'], rows)


def cash_table(totals):
    rows = []
    for name, label in NAMES.items():
        if name not in totals:
            continue
        m = totals[name]['metrics']
        cash = totals[name]['money'] or {}
        rows.append([label, units(m['mm'],KM), units(m['paid_ms'],60*MIN), m['changes'],
                     *[money(cash.get(k)) for k in ('committed_fees','optional_fees','optional_earned','vehicle',
                                                   'labor','disruption','service_penalty','decline_penalty','fixed')]])
    return table(['Run','km','Paid h','Changes','Book fees','Optional fees','Optional earned','Van km cost',
                  'Extra pay','Disruption','SLA / failure','Declines','Fixed scheduled'],rows)


def invoice_example(days):
    choices = []
    for day in days:
        for i, j in day['jobs'].items():
            if j['invoice'] is not None and (j['quote'] or {}).get('eligible'):
                choices.append((day, i, j))
    if not choices:
        return '<p>No linked binding quote and invoice available.</p>'
    day, i, j = next((row for row in choices if row[2]['cancel_ms'] is not None and row[2]['invoice']['cancel_fee']), choices[0])
    q, bill = j['quote'], j['invoice']
    return table(['Day','Order','Release','Quote','Pickup','Service','Cancel request','Invoice fee','Cancellation charged'],
                 [[day['day'],i,minute(j['release']),money(q['fee']),q['pickup_min'],q['start_min'],
                   minute(j['cancel_ms']),money(bill['fee']),money(bill['cancel_fee'])]])


def actions(day):
    def desc(r):
        if not r:
            return '—'
        result = [r['action'], r.get('van'), r['status'], 'at '+minute(r['start']) if r['start'] is not None else None]
        if r['action'] == 'external':
            result.append('fee '+money(r.get('fee'))+' / cancel '+money(r.get('cancel_fee')))
        if r.get('penalty'):
            result.append('penalty '+money(r['penalty']))
        return ' · '.join(x for x in result if x)
    rows = []
    for i, j in sorted(day['jobs'].items(), key=lambda x:(x[1]['release'],x[0])):
        q = j['quote']
        quote = (f"{money(q['fee'])} · pickup {q['pickup_min']} · service {q['start_min']}" if q and q['eligible']
                 else 'Unavailable' if q else 'Missing' if j['release'] else 'Morning')
        rows.append([i, j['tier'], minute(j['release']), minute(j['due']), quote, minute(j['cancel_ms']),
                     *[desc(day['runs'].get(k,{}).get('jobs',{}).get(i)) for k in NAMES if k in day['runs']]])
    return table(['ID','Tier','Decision','Due','Binding terms','Later cancel',*[v for k,v in NAMES.items() if k in day['runs']]],rows)


def price_switches(days):
    rows = []
    for day in days:
        for pct in GRID:
            run = day['sweeps'][f'redispatch_{pct}']
            for x in run['switches']:
                fee = x['quote_fee']
                rows.append([day['day'],x['order'],NAMES[x['fleet']],f'{pct}%',money(fee),
                             money((fee*pct+50)//100 if fee is not None else None), x['nominal'], x['action'],
                             'Pass' if run['ok'] else 'Blocked'])
    if not rows:
        return '<p>No fulfillment method switched on the tested price grid.</p>'
    return ('<details><summary>Which orders switched between van and carrier or decline?</summary>'
            '<p>All quotes moved together; an earlier choice can also change a later dispatch. These are not isolated order thresholds.</p>'+
            table(['Day','ID','Fleet','Test','Original','Test price','Original action','Rerun action','Gate'],rows)+'</details>')


def memo(data):
    s, cfg, days = data['summary'], data['config'], data['days']
    cv, totals, sweeps = s['coverage'], s['totals'], s['sweeps']
    base = sweeps['redispatch_100']
    count = len(days)
    fixed = sum(cfg['reserve'].values())
    book = 'Committed book' if cfg['book']=='committed' else 'Optional demand · separate tiers'
    out = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\';style-src \'unsafe-inline\'">',
           '<title>Staffed van decision · Tourmill</title><style>'+STYLE+
           'th:first-child,td:first-child{position:sticky;left:0;background:#f4f7f5;min-width:118px;text-align:left}td{min-width:74px}.step{grid-template-columns:34% 1fr 19%}h3{margin-bottom:5px}header strong{color:#fff}</style><main><header>',
           f'<div class="banner">{esc(data["notice"])}</div><p>TOURMILL &nbsp; / &nbsp; {book} · {count} shifts · {esc(days[0]["day"])} to {esc(days[-1]["day"])}</p>',
           f'<p>Evidence: {s["issues"]} exceptions · {cv["outcomes"]}/{cv["orders"]} outcomes · {cv["assignments"]}/{cv["orders"]} assignments · '
           f'{cv["invoices"]}/{cv["expected_invoices"]} invoices · {cv["quote_records"]}/{cv["releases"]} availability records · {cv["activity"]}/{cv["vans"]} van-days.</p>']
    if s['reason']:
        out.append('<h1>Recommendation withheld</h1><p>'+esc(s['reason'])+' All figures below are diagnostic only.</p>')
    else:
        title = ('Sensitive to assumptions' if 'sensitive' in s['conditions'].values() else
                 'Scheduled reserve: '+s['conditions']['scheduled'])
        out.append(f'<h1>{esc(title)}</h1><p>At {money(fixed)} per staffed shift, scheduled: <strong>{money(base["scheduled"])}</strong> '
                   f'over the period. Pay only when used: <strong>{money(base["on_use"])}</strong>. Positive is better than the same policy with today’s fleet.</p>')
        out.append(tiles([('Break-even / scheduled day',money(base['daily'])),('Break-even / active day',money(base['active_daily'])),
                          ('Before fixed charges',money(base['before'])),('Reserve active',f"{base['active']} / {count}"),
                          ('Current fleet vs incumbent',money(s['current_gain']))]))
        out.append(f'<p>Scheduled: {esc(s["conditions"]["scheduled"])}. On use: {esc(s["conditions"]["on_use"])}. '
                   'Current-fleet comparison uses 6B vs simulated incumbent, not recorded invoices. No purchase recommendation.</p>')
    out.append('</header><section><h2>When does the reserve pay?</h2>')
    r = cfg['reserve']
    out.append(f'<p>Staffed reserve: {money(r["vehicle"])} van + {money(r["driver"])} driver through minute {cfg["sunk_until_min"]} + {money(r["overhead"])} overhead. '
               'Existing base wages are sunk. Extra pay is only the time after that boundary to each van’s last return. An unused scheduled van is still billed.</p>')
    rows = []
    for pct in (*GRID,'zero'):
        fixed_run, changed = sweeps[f'fixed_{pct}'], sweeps[f'redispatch_{pct}']
        rows.append(['No OT / change cost' if pct=='zero' else f'{pct}% of quote',money(fixed_run['scheduled']),
                     money(changed['scheduled']),money(fixed_run['on_use']),money(changed['on_use']),
                     money(changed['daily']),money(changed['active_daily']),changed['actions_changed'],changed['blocked_days']])
    out.append(table(['Price test','Fixed scheduled','Rerun scheduled','Fixed on use','Rerun on use','Max / scheduled day',
                      'Max / active day','Changed choices','Blocked days'],rows))
    out.append('<p>Fixed = reprice the same choices. Rerun = dispatch again at the altered terms. Changed choices count internal / carrier / decline switches vs nominal across both fleets. '
               'No OT / change cost sets both rates to zero, not the observed hours. All tests are prospective; invoices are untouched.</p>')
    for basis, name in [('scheduled','scheduled'),('on_use','on use')]:
        series = [(p,sweeps[f'redispatch_{p}']) for p in GRID]
        brackets = [f'{a}–{b}%' for (a,x),(b,y) in zip(series, series[1:]) if not x['blocked_days'] and not y['blocked_days']
                    and (x[basis] > 0) != (y[basis] > 0)]
        tested = [x['daily' if basis=='scheduled' else 'active_daily'] for _,x in series if not x['blocked_days']]
        tested = [v for v in tested if v is not None]
        interval = f'{money(min(tested))} to {money(max(tested))}' if tested else 'unavailable'
        out.append(f'<p>Break-even range ({name}): <b>{interval}</b>. Profitability switches between adjacent tested prices: '
                   f'{", ".join(brackets) or "none established"}. No interpolation or monotonicity assumed.</p>')
    out.append(price_switches(days))
    out.append('</section><section><h2>What changes for customers?</h2>')
    if s['current_bridge']:
        x = s['current_bridge']
        optional = x['optional_earned']+x['optional_fees']+x['decline_penalty']
        out.append(f'<p>With today’s fleet, 6B vs incumbent replay: <b>{money(s["current_gain"])}</b> net. '
                   f'Committed courier fees avoided: {money(x["committed_fees"])}. Optional margin less optional fees and declines: '
                   f'{money(optional)} change. Shared van, labor and other costs: {money(s["current_gain"]-optional-x["committed_fees"])} impact.</p>')
    out.append(totals_table(totals))
    out.append('<p>All costs include applicable fixed charges. Lower cost alone is not a win. Counts include morning jobs. Optional service and low-margin service (≤ $12.50) use all offers in their own groups, including cancellations. Unserved means an obligation was not fulfilled; optional declines are separate. A dash means unavailable or no denominator.</p>')
    if 'candidate_minus' not in totals:
        out.append('<p>N−1 unsupported for the full period: no removable idle van on one or more shifts. No morning load is deleted.</p>')
    out.append(cash_table(totals)+'</section><section><h2>From courier fees to net difference</h2>')
    out.append('<p>6B N+1 vs 6B N at recorded quotes. Green helps; rust hurts. No second credit for avoided bills. Shared costs stay on the route ledger.</p>'+waterfall(base))
    out.append('<h3>One invoice to check</h3>'+invoice_example(days)+'<p>Minutes from shift start. Before pickup a cancellation voids the bill. From pickup until service the full fee is a cancellation charge; after service starts the delivery stands.</p></section>')
    daily, detail = [], []
    for day in days:
        pair = day['sweeps']['redispatch_100']
        a,b = [day['runs'][k]['metrics'] for k in ('candidate','candidate_plus')]
        daily.append([day['day'], 'Yes' if pair['active'] else 'Idle', a['completed'], b['completed'],
                      b['unserved'], b['late'], money(pair['before']), money(pair['scheduled']), money(pair['on_use']),
                      'Check' if day['issues'] or not pair['ok'] else 'Pass'])
        detail.append(f'<details><summary>{esc(day["day"])} · {len(day["jobs"])} orders · {len(day["issues"])} evidence exceptions</summary>')
        for msg in day['issues']:
            detail.append('<p class="bad">'+esc(msg)+'</p>')
        for key, run in day['runs'].items():
            for reason in sorted(set(run.get('diagnostics', []))):
                detail.append('<p class="bad">'+esc(NAMES[key]+': '+reason)+' · insertion diagnostic only</p>')
        detail.append(actions(day)+cash_table(day['runs']))
        actual = day['runs']['observed']['activity']
        replay = day['runs'].get('incumbent',{}).get('activity',{})
        detail.append(table(['Van','Recorded km','Replay km','Recorded duty min','Replay duty min','Recorded return','Replay return'],
                            [[van,*[units(source.get(van,{}).get(k),scale) for k,scale in [('mm',KM),('ms',MIN),('last',MIN)]
                                    for source in (actual,replay)]] for van in sorted(day['initial'])])+'</details>')
    out.append('<section><h2>Daily results · including losses</h2>'+table(['UTC date','Reserve','N done','N+1 done','N+1 unserved',
               'N+1 late','Before fixed','Scheduled','On use','Gate'],daily))
    out.append('<p>Expand a date to check which deliveries went outside and which commitments changed. Times are minutes from shift start.</p>'+''.join(detail)+'</section>')
    out.append('<section><h2>What this can and cannot tell us</h2><p>Road prioritizes internal delivery. Myopic compares immediate extra van expense with a valid fee. 6B also values future availability and disruption. '
               'Never decline committed work for margin. A quote needs a remaining daily reservation, timely pickup, adequate capacity and a feasible service start. '
               'There is no universal courier price cutoff. The choice depends on each van’s lock, route and wage boundary.</p>'
               '<p>One depot, static directed times, estimated service, assumed carrier performance, single seed. No driver breaks or uncertain traffic. '
               'The active-day price is conditional on an on-demand staffing agreement, not a prediction of staffing needs. No annualization. No orders excluded.</p>'
               '<p>Rebuild offline with <code>sh tools/replay/pilot fleet report INPUT RUN/decisions.json NEW_OUTPUT</code>. '
               'See orders.csv, days.csv and report.json for full evidence.</p><details><summary>Inputs, assumptions and engine fingerprints</summary><pre>'+
               esc(json_text({k:data[k] for k in ('config','hashes','engine','decisions_sha256')}))+'</pre></details></section></main></html>')
    return '\n'.join(out)+'\n'


def export(data, dest):
    (dest/'report.html').write_text(memo(data), encoding='utf-8')
    with (dest/'orders.csv').open('x', encoding='utf-8', newline='') as orders, (dest/'days.csv').open('x', encoding='utf-8', newline='') as days:
        ow, dw = csv.writer(orders), csv.writer(days)
        cols = ['source','day','run','service_scope','evidence_issues']
        ow.writerow(cols+['id','tier','release_ms','due_ms','qty','margin','decline_penalty','quote_fee','pickup_min',
                          'quoted_start_min','cancel_ms','invoice_fee','invoice_cancel','action','van','status','start_ms',
                          'late','fee','cancel_fee','penalty','earned'])
        metrics = list(data['summary']['totals']['candidate']['metrics'])
        cash = list(data['summary']['totals']['candidate']['money'])
        dw.writerow(cols+['reserve_active',*metrics,*cash])
        for day in data['days']:
            for key in NAMES:
                if key not in day['runs']:
                    continue
                run = day['runs'][key]
                base = [data['notice'],day['day'],key,gate(run),len(day['issues'])]
                dw.writerow([safe(v) for v in base+[run['active'],*[run['metrics'][k] for k in metrics],
                             *[(run['money'] or {}).get(k) for k in cash]]])
                for i, j in sorted(day['jobs'].items()):
                    r, q, bill = run['jobs'][i], j['quote'] or {}, j['invoice'] or {}
                    row = base+[i,j['tier'],j['release'],j['due'],j['qty'],j.get('margin'),j.get('decline_penalty'),
                                q.get('fee'),q.get('pickup_min'),q.get('start_min'),j['cancel_ms'],bill.get('fee'),
                                bill.get('cancel_fee'),*[r.get(k) for k in ('action','van','status','start','late',
                                                                          'fee','cancel_fee','penalty','earned')]]
                    ow.writerow([safe(v) for v in row])
