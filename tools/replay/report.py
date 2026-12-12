"""Deterministic offline exports. No scripts, external fonts or live links."""
import csv
import json
from html import escape
from inputs import KM, MIN, SCENARIOS
from ledger import COSTS, MODES

BANNER = 'Synthetic demonstration — not customer savings.'
NAMES = ['Observed', 'Incumbent replay', 'Insertion', 'Tourmill']
LABELS = ['Carrier fees avoided', 'Cancellation charges', 'Vehicle distance', 'Regular labor',
          'Overtime', 'Service penalties', 'Commitment changes']


def json_text(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)+'\n'


def safe(value):
    if isinstance(value, str) and (value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n'))):
        return "'"+value
    return value


def reconciliation(data, path):
    columns = ['action', 'van', 'status', 'start', 'late', 'fee', 'cancel_fee', 'penalty', 'reason']
    with path.open('x', encoding='utf-8', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['source', 'day', 'id', 'known_ms', 'release_ms', 'open_ms', 'due_ms', 'qty', 'service_ms',
                         'cancel_ms', 'quote_known_min', 'quote_expiry_min', 'eligible', 'eta_min', 'quoted_fee',
                         'quoted_cancel_fee', 'invoice_fee', 'invoice_cancel_fee', 'recovered', 'service_loss'] +
                        [f'{m}_{k}' for m in MODES for k in columns])
        for day in data['days']:
            comp = day.get('comparison')
            for i, j in sorted(day['known'].items()):
                q, inv = j['quote'] or {}, day['invoices'].get(i, {})
                values = [BANNER if data['config']['synthetic'] else 'private pilot', day['day'], i,
                          j['known'], j['release'], j['open'], j['due'], j['qty'], j['service'], j['cancel_ms'],
                          *(q.get(k) for k in ('known_min', 'expires_min', 'eligible', 'eta_min', 'fee', 'cancel_fee')),
                          inv.get('fee'), inv.get('cancel_fee'), i in comp['recovered'] if comp else None,
                          i in comp['service_losses'] if comp else None]
                for mode in MODES:
                    row = day['runs'].get(mode, {}).get('jobs', {}).get(i, {})
                    values.extend(row.get(k) for k in columns)
                writer.writerow([safe(x) for x in values])


def money(cents):
    if cents is None:
        return '—'
    v = abs(cents)
    return ('−' if cents < 0 else '')+f'${v//100:,}.{v%100:02}'


def units(n, unit, suffix=''):
    return '—' if n is None else f'{n/unit:,.2f}'+suffix


def minute(v):
    return '—' if v is None else f'{v/MIN:.3f}'.rstrip('0').rstrip('.')


def esc(v):
    return escape(str(v if v is not None else '—'), quote=True)


def table(head, rows):
    def row(tag, values):
        return '<tr>'+''.join(f'<{tag}>{esc(x)}</{tag}>' for x in values)+'</tr>'
    return ('<div class="scroll"><table><thead>'+row('th', head)+'</thead><tbody>'+
            ''.join(row('td', values) for values in rows)+'</tbody></table></div>')


def tiles(items):
    return '<div class="tiles">'+''.join(f'<div>{esc(k)}<strong>{esc(v)}</strong></div>' for k, v in items)+'</div>'


STYLE = '''
*{box-sizing:border-box}body{background:#f1f4f0;color:#172c35;font:16px/1.5 system-ui,sans-serif;margin:0}
main{max-width:1180px;margin:auto;padding:24px}header,section{background:white;border-radius:16px;padding:24px;margin-bottom:18px}
header{background:#113b42;color:white}header p{color:#daedeb}.banner{background:#ffdb8a;color:#452d00;font-weight:750;display:inline-block;padding:5px 12px;border-radius:5px}
h1{font-size:clamp(25px,4vw,42px);letter-spacing:-.04em;line-height:1.15;margin:20px 0 10px}h2{font-size:23px;letter-spacing:-.03em;margin:0 0 10px}p{color:#425660;margin:10px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:18px 0}.tiles div{background:#e8f2ef;border-radius:10px;padding:12px;color:#305456;font-size:14px}.tiles strong{display:block;font-size:23px;color:#123e40;font-variant-numeric:tabular-nums}
.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}th,td{text-align:right;border-bottom:1px solid #dde5e2;padding:9px;vertical-align:top}th:first-child,td:first-child{text-align:left}th{color:#425b5a;background:#f4f7f5}td{min-width:80px}details{border-top:1px solid #e2e9e5;padding:12px 0}summary{font-weight:650;cursor:pointer}.bad{color:#942f1c}.step{display:grid;grid-template-columns:30% 1fr 20%;align-items:center;gap:8px;font-size:14px;margin:6px 0}.step b{text-align:right}.step i{display:block;height:17px;background:#08796c;border-radius:3px}.step i.down{background:#bb5636}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}small{font-size:13px}a{color:inherit}
@media(max-width:640px){main{padding:8px}header,section{padding:14px}.step{font-size:12px}.tiles{grid-template-columns:1fr 1fr}}
@media print{body{background:white}main{padding:0}header{color:#172c35;background:white}header p{color:#172c35}section{break-inside:avoid}.scroll{overflow:visible}td,th{min-width:0;font-size:10px;padding:3px}}
'''


def waterfall(s):
    amounts = s['waterfall']
    stops = [0]
    for k in COSTS:
        stops.append(stops[-1]+amounts[k])
    floor = min(stops)
    span = max(1, max(stops)-floor)
    bars = []
    for label, a, b in zip(LABELS+['Net cost difference'], stops[:-1]+[0], stops[1:]+[s['net']['base']], strict=True):
        offset, width = 100*(min(a, b)-floor)/span, 100*abs(b-a)/span
        bars.append(f'<div class="step"><span>{label}</span><div><i class="{"down" if b<a else "up"}" '
                    f'style="margin-left:{offset:.4f}%;width:{width:.4f}%"></i></div><b>{money(b-a)}</b></div>')
    cost = s['extra_internal']
    count = s['recovered']
    per = money((1 if cost >= 0 else -1)*((abs(cost)+count//2)//count)) if count else 'not defined (no recoveries)'
    return ('<section><h2>Where the difference comes from</h2><p>Incumbent replay minus Tourmill, base rates. '
            'Green reduces cost; rust adds cost. Each bar starts where the last finished.</p>'+''.join(bars)+
            f'<p>Extra vehicle, labor and change costs per recovered delivery: <b>{per}</b>. '
            'Portfolio ratio only, not an allocation to individual jobs. At unchanged routes and service, '
            f'break-even requires <b>{money(s["break_even_external"])}</b> less external spend, including cancellation charges. '
            'A negative threshold means internal and penalty reductions would absorb that much additional spend.</p></section>')


def order_table(day):
    def describe(r):
        if not r:
            return '—'
        facts = [r['action'], r.get('van'), r['status'], r.get('reason')]
        if r['start'] is not None:
            facts.append('start '+minute(r['start']))
        if r['action'] == 'external':
            facts.append('fee '+money(r['fee'])+' / cancel '+money(r['cancel_fee']))
        if r.get('penalty'):
            facts.append('penalty '+money(r['penalty']))
        return ' · '.join(x for x in facts if x)
    rows = []
    for i, j in sorted(day['known'].items(), key=lambda x: (x[1]['release'], x[0])):
        q = j['quote']
        quote = (f"{money(q['fee'])} / cancel {money(q['cancel_fee'])}, ETA +{q['eta_min']} min, "
                 f"{'eligible' if q['eligible'] else 'ineligible'}, valid {q['known_min']}–{q['expires_min']}") if q else 'No current quote'
        facts = (f"Known {minute(j['known'])} · decide {minute(j['release'])} · {j['qty']} units · "
                 f"window {minute(j['open'])}–{minute(j['due'])} · service {minute(j['service'])} min · {quote}")
        if j['cancel_ms'] is not None:
            facts += ' · later cancellation request '+minute(j['cancel_ms'])
        rows.append([i, facts]+[describe(day['runs'].get(m, {}).get('jobs', {}).get(i)) for m in MODES])
    return table(['Order', 'At release (minutes)', *NAMES], rows)


def html(data):
    days, s, cfg = data['days'], data['summary'], data['config']
    banner = BANNER if cfg['synthetic'] else 'Private historical model — not realized savings.'
    out = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
           '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">',
           '<title>Tourmill | Dispatch review</title><style>'+STYLE+'</style><main><header>',
           f'<div class="banner">{banner}</div><p>TOURMILL &nbsp; / &nbsp; PARTS DELIVERY REVIEW &nbsp; · &nbsp; {esc(days[0]["day"])} to {esc(days[-1]["day"])}</p>']
    if s['headline']:
        net = s['headline']
        out.append(f'<h1>{money(net["base"])} modeled operating difference</h1><p>Range {money(min(net.values()))} to {money(max(net.values()))} '
                   'across three rate assumptions. Positive means lower spend. Compared with replaying existing decisions, not actual invoices alone.</p>')
    else:
        out.append(f'<h1>Savings estimate withheld</h1><p>{esc(s["reason"])}. Cost differences below are diagnostics only.</p>')
    coverage = {k: sum(day['coverage'][k] for day in days) for k in days[0]['coverage']}
    out.append(f'<p>Data checks: {s["issues"]} exceptions · {coverage["outcomes"]}/{coverage["orders"]} outcomes · '
               f'{coverage["assignments"]}/{coverage["orders"]} assignments · {coverage["invoices"]}/{coverage["expected_invoices"]} invoices · '
               f'{coverage["activity"]}/{coverage["vans"]} van-days recorded.</p>')
    if 'delta' in s:
        x = s['delta']
        out.append(tiles([('Recovered deliveries', s['recovered']), ('Extra driving', units(x['mm'], KM, ' km')),
                          ('Extra paid duty', units(x['duty_ms'], MIN*60, ' h')), ('Completed change', f"{x['completed']:+d}"),
                          ('Promises worse', s['losses']), ('Plan changes Δ', f"{x['changes']:+d}")]))
    out.append('</header><section><h2>What happened and what might change</h2>')
    rows = []
    for k, label in [('completed', 'Completed'), ('outsourced', 'Courier bookings'), ('canceled', 'Canceled'),
                     ('unserved', 'Unserved'), ('late', 'Missed windows'), ('unknown', 'Unknown outcome'),
                     ('changes', 'Changed commitments'), ('mm', 'Van km'), ('duty_ms', 'Paid duty hours'),
                     ('overtime_ms', 'Overtime hours'), ('external_spend', 'External spend'), ('total', 'Operating cost')]:
        values = []
        for mode in MODES:
            total = s['totals'].get(mode, {})
            val = total.get('total') if k == 'total' else total.get('metrics', {}).get(k)
            values.append(money(val) if k in ('total', 'external_spend') else units(val, KM) if k == 'mm'
                          else units(val, 60*MIN) if k.endswith('_ms') else val)
        rows.append([label, *values])
    out.append(table(['Whole period', *NAMES], rows))
    out.append('<p>Observed uses records and invoices with the same internal rates. The other columns simulate each dispatch independently. '
               'Carrier delivery at quoted ETA is an assumption, not a recorded outcome. A dash means unavailable.</p></section>')
    if 'waterfall' in s:
        out.append(waterfall(s))
    rows, details, worse = [], [], []
    for day in days:
        comp, residual = day.get('comparison'), day.get('residual', {})
        loss = comp and (comp['net']['base'] < 0 or comp['service_losses'])
        if loss:
            worse.append(day['day'])
        rows.append([day['day'], len(day['issues']), units(residual.get('mm'), KM), units(residual.get('duty_ms'), 60*MIN),
                     money(residual.get('external_spend')), residual.get('completed'), len(comp['recovered']) if comp else None,
                     len(comp['service_losses']) if comp else None, money(comp['net']['base']) if comp else '—'])
        details.append(f'<details><summary>{esc(day["day"])} · {len(day["known"])} orders</summary>')
        details.extend(f'<p class="bad">{esc(issue)}</p>' for issue in day['issues'])
        if comp:
            details.append(f'<p>Recovered: {esc(", ".join(comp["recovered"]) or "none")} · Worse service: {esc(", ".join(comp["service_losses"]) or "none")}</p>')
        details.append(order_table(day))
        details.append(table(['Van · actual vs replay', 'Observed km', 'Replay km', 'Observed duty h', 'Replay duty h'],
                      [[v, *[units(day['runs'].get(m, {}).get('activity', {}).get(v, {}).get(k), divisor)
                              for k, divisor in [('mm', KM), ('ms', MIN*60)] for m in ('observed', 'incumbent')]]
                       for v in sorted(day['initial'])]))
        details.append(table(['Day cost, base', *NAMES], [[k, *[money(day['runs'].get(m, {}).get('costs', {}).get('base', {}).get(k))
                       for m in MODES]] for k in (*COSTS, 'total')]))
        details.append('</details>')
    out.append('<section><h2>Days to challenge</h2><p>Higher cost or worse service: <b>'+esc(', '.join(worse) or 'none among comparable days')+'</b>. '
               'Residuals (Δ) are incumbent replay minus observed. Last three columns compare Tourmill with incumbent replay.</p>')
    out.append(table(['Day', 'Issues', 'Δ km', 'Δ hours', 'Δ fees', 'Δ done', 'Recovered', 'Worse service', 'Net'], rows))
    out.append('<p>Expand a date for the order evidence. Shared costs stay at day level. Time is relative to shift start.</p>')
    out.extend(details)
    out.append('</section><section><h2>Assumptions and audit trail</h2>')
    out.append(table(['Rates', 'Per km', 'Per hour', 'OT / h', 'Unserved', 'Late', 'Change', 'Net diagnostic'],
                     [[k, *[money(cfg['rates'][k][rate]) for rate in ('per_km', 'per_hour', 'overtime_hour', 'unserved', 'late', 'change')],
                       money(s.get('net', {}).get(k))] for k in SCENARIOS]))
    out.append(f'<p>Shift starts {cfg["start_utc_min"]//60:02d}:{cfg["start_utc_min"]%60:02d} UTC, lasts {cfg["shift_min"]} min. '
               f'Capacity {cfg["capacity"]} units per van, {cfg["reload_min"]} min reload, {cfg["courier_slots"]} courier bookings per day. '
               f'Overtime starts after {cfg["regular_min"]} duty minutes per van. A van-day distance or duty gap above 10% of recorded activity blocks the headline.</p>')
    out.append('<p>One depot. Paid duty is departure to return including waiting and service; overtime replaces regular pay. Depot idle, reload labor and fixed costs excluded. '
               'A change is a driver or surviving-successor change on existing work. Recovery requires an outsourced completion becoming an internal completion. '
               'Static directed roads, fixed service estimates, no traffic or carrier reliability model. One seed; rates are scenarios, not confidence bounds. No annual projection.</p>')
    out.append('<p>Regenerate from the same bundle and saved decisions: <code>sh tools/replay/pilot report INPUT RUN/decisions.json NEW_OUTPUT</code>. '
               'See report.json for executed legs, costs and exact times. No orders excluded.</p><details><summary>Configuration, source pins and SHA-256 inputs</summary><pre>'+
               esc(json_text({k: data[k] for k in ('config', 'engine', 'hashes')}))+'</pre></details></section></main></html>')
    return '\n'.join(out)+'\n'
