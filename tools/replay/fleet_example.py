"""Fictional rush shifts. Historical rows are specified independently of policy output."""
import csv
import json
from datetime import date, timedelta
from inputs import DEPOT, KM, MIN
from terms import fields


def generate(folder, optional=False, count=14):
    folder.mkdir(parents=True, exist_ok=False)
    c = dict(version='replay-v2', synthetic=True, timezone='UTC', currency='USD', time_unit='ms',
             distance_unit='mm', start_utc_min=780, shift_min=90, capacity=4, reload_min=5,
             slots_rule='daily', courier_slots=4, cutoff_min=70, invoice_rule='pickup',
             wage_rule='sunk_until', sunk_until_min=40, seed=8701,
             book='optional' if optional else 'committed',
             rates=dict(per_km=50, overtime_hour=1800, change=25, unserved=8000, late=2500),
             reserve=dict(vehicle=600, driver=1700, overhead=200))
    (folder/'config.json').write_text(json.dumps(c, indent=2)+'\n', encoding='utf-8')
    headers = fields(c)
    data = {k: [] for k in headers}
    for index in range(count):
        day = (date(2026, 3, 2)+timedelta(days=index)).isoformat()

        def add(name, *values):
            data[name].append((day, *values))

        add('fleet', 'V1', 'A')
        add('orders', 'A', 0, 0, 0, 10, 4, 2)
        add('outcomes', 'A', 'completed', 5*MIN, 'V1')
        add('activity', 'V1', 6*KM, 14*MIN, 14*MIN)
        # Early promise while the morning van is locked. Two peaks per week.
        fee = [3400, 200, 3700, 2100, 6500, 2900, 350, 3200, 2700, 2100, 4400, 7500, 200, 2400][index]
        cancel = {2: 4, 9: 5}.get(index)
        orders = [('B', 3, 11, fee)]
        if index in (1, 4, 8, 11):
            orders.append(('C', 3, 12, 3600))
        if index not in (0, 6, 12):
            orders.append(('D', 32, 55, 500 if index % 2 else 1400))
        if optional:
            orders.append(('O', 52, 75, 800))
        spend = 0
        for i, at, due, price in orders:
            add('orders', i, at, at, at, due, 2, 2)
            add('events', at, 'release', i)
            add('quotes', i, at, at+1, 1, at+2, at+7, 4, price)
            if optional:
                if i == 'O':
                    add('offers', i, 'optional', at, 1000, 50)
                    add('assignments', i, at, 'declined', '', '')
                    add('outcomes', i, 'declined', '', '')
                    continue
                add('offers', i, 'committed', at, '', '')
            add('assignments', i, at, 'external', '', '')
            if i == 'B' and cancel:
                add('events', cancel, 'cancel', i)
                add('outcomes', i, 'canceled', '', '')
                price = price if cancel >= at+2 else 0
                add('invoices', i, 0, price)
            else:
                add('outcomes', i, 'completed', (at+7)*MIN, '')
                add('invoices', i, price, 0)
            spend += price
        nodes = [DEPOT, 'A']+[i for i, *_ in orders]
        for a in nodes:
            for b in nodes:
                if a != b:
                    add('arcs', a, b, (7*(a != DEPOT)+5*(b != DEPOT))*MIN,
                        (4*(a != DEPOT)+2*(b != DEPOT))*KM)
        add('controls', 1+len(orders)-bool(cancel)-optional, int(bool(cancel)), 0, spend, 0,
            *([1, 1] if optional else []))
    for name, rows in data.items():
        with (folder/(name+'.csv')).open('w', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream, lineterminator='\n')
            writer.writerow(headers[name].split(','))
            writer.writerows(rows)
